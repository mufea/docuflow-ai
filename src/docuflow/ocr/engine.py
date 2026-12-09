from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz
from PIL import Image, UnidentifiedImageError

from docuflow.exceptions import (
    EncryptedPdfError,
    EngineUnavailableError,
    FileTooLargeError,
    InvalidFileError,
    PageRangeError,
    TooManyPagesError,
    TransientError,
    UnsupportedFormatError,
)
from docuflow.pdf.ranges import validate_pages
from docuflow.pdf.sniff import require_pdf, sniff_file

logger = logging.getLogger("docuflow.ocr")

TESSERACT_LIMITS = [
    "OCR accuracy depends on scan quality, language, and fonts.",
    "Handwriting and low-contrast scans may produce incomplete text.",
]

RAPIDOCR_LIMITS = [
    "Built-in OCR (RapidOCR ONNX). Tesseract is used when installed.",
    "OCR accuracy depends on scan quality, language, and fonts.",
    "Handwriting and low-contrast scans may produce incomplete text.",
]

_UNAVAILABLE = (
    "OCR is unavailable. Keep OCR_ENABLED=true. The API includes a built-in RapidOCR engine; Tesseract is optional."
)

_rapid_lock = threading.Lock()
_rapid_engine: Any | None = None
_rapid_engine_failed = False
_ocr_deadline: ContextVar[float | None] = ContextVar("docuflow_ocr_deadline", default=None)
_PDF_ZOOM = 2
_IMAGE_MIMES = {"image/jpeg", "image/png"}
_EMPTY_PAGE_WARNING = "No text was recognized on this page."
_PASSTHROUGH_ERRORS = (
    TransientError,
    EncryptedPdfError,
    FileTooLargeError,
    TooManyPagesError,
    PageRangeError,
    InvalidFileError,
    UnsupportedFormatError,
)


def find_tesseract() -> str | None:
    return shutil.which("tesseract")


def builtin_ocr_available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        import rapidocr  # noqa: F401
    except ImportError:
        return False
    return True


def _get_rapidocr() -> Any:
    global _rapid_engine, _rapid_engine_failed
    if _rapid_engine is not None:
        return _rapid_engine
    with _rapid_lock:
        if _rapid_engine is not None:
            return _rapid_engine
        if _rapid_engine_failed:
            raise EngineUnavailableError(_UNAVAILABLE)
        try:
            from rapidocr import RapidOCR

            _rapid_engine = RapidOCR()
        except Exception:
            _rapid_engine_failed = True
            logger.exception("RapidOCR engine failed to initialize")
            raise EngineUnavailableError(_UNAVAILABLE) from None
        return _rapid_engine


def _clean_ocr_line(item: Any) -> str:
    if item is None:
        return ""
    return str(item).strip()


def texts_from_rapidocr(result: Any) -> str:
    if result is None:
        return ""
    txts = getattr(result, "txts", None)
    if txts:
        return "\n".join(part for part in (_clean_ocr_line(item) for item in txts) if part)
    payload: Any = result
    if isinstance(result, tuple) and result:
        first = result[0]
        nested = getattr(first, "txts", None)
        if nested:
            return "\n".join(part for part in (_clean_ocr_line(item) for item in nested) if part)
        payload = first
    if isinstance(payload, list):
        lines: list[str] = []
        for item in payload:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                lines.append(_clean_ocr_line(item[1]))
            else:
                lines.append(_clean_ocr_line(item))
        return "\n".join(line for line in lines if line)
    return _clean_ocr_line(result)


def _check_deadline() -> None:
    deadline = _ocr_deadline.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise TransientError("OCR timed out.")


def _remaining_seconds() -> int | None:
    deadline = _ocr_deadline.get()
    if deadline is None:
        return None
    remaining = int(deadline - time.monotonic())
    if remaining < 1:
        raise TransientError("OCR timed out.")
    return remaining


def _render_pdf_page(page: fitz.Page, *, max_image_pixels: int) -> Image.Image:
    width = max(1, int(round(page.rect.width * _PDF_ZOOM)))
    height = max(1, int(round(page.rect.height * _PDF_ZOOM)))
    if width * height > max_image_pixels:
        raise FileTooLargeError("Image exceeds the maximum pixel count.")
    pixmap = page.get_pixmap(matrix=fitz.Matrix(_PDF_ZOOM, _PDF_ZOOM), alpha=False)
    try:
        if pixmap.width * pixmap.height > max_image_pixels:
            raise FileTooLargeError("Image exceeds the maximum pixel count.")
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    finally:
        pixmap = None


def rasterize_pdf_pages(
    source: Path,
    *,
    password: str | None = None,
    pages: list[int] | None = None,
    max_image_pixels: int = 40_000_000,
) -> list[tuple[int, Image.Image]]:
    """Eager raster helper. ``OcrEngine.run`` does not use it; it renders one page at a time."""
    require_pdf(source)
    doc = fitz.open(source.as_posix())
    frames: list[tuple[int, Image.Image]] = []
    try:
        if doc.is_encrypted and (not password or not doc.authenticate(password)):
            raise EncryptedPdfError("This PDF is encrypted. Supply the document password to continue.")
        selected = pages or list(range(1, doc.page_count + 1))
        for page_no in selected:
            page = doc.load_page(page_no - 1)
            frames.append((page_no, _render_pdf_page(page, max_image_pixels=max_image_pixels)))
    finally:
        doc.close()
    return frames


@dataclass
class OcrPage:
    page: int
    text: str
    processing_method: str = "ocr"
    engine: str | None = None
    confidence: float | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class OcrResult:
    pages: list[OcrPage]
    engine: str
    available: bool
    limitations: list[str]
    warnings: list[str] = field(default_factory=list)


class OcrEngine:
    def __init__(
        self,
        *,
        enabled: bool = True,
        language: str = "eng",
        max_pages: int = 400,
        max_image_pixels: int = 40_000_000,
        timeout_seconds: float = 120,
    ) -> None:
        self.enabled = enabled
        self.language = language
        self.max_pages = max_pages
        self.max_image_pixels = max_image_pixels
        self.timeout_seconds = timeout_seconds

    def status(self) -> dict[str, Any]:
        tesseract = bool(find_tesseract())
        rapidocr = builtin_ocr_available()
        engine = None
        if self.enabled and tesseract:
            engine = "tesseract"
        elif self.enabled and rapidocr:
            engine = "rapidocr"
        return {
            "enabled": self.enabled,
            "tesseract": tesseract,
            "rapidocr": rapidocr,
            "available": bool(self.enabled and (tesseract or rapidocr)),
            "engine": engine,
            "language": self.language,
        }

    def run(self, source: Path, *, password: str | None = None, pages: list[int] | None = None) -> OcrResult:
        status = self._require_ready()
        token = _ocr_deadline.set(time.monotonic() + self.timeout_seconds)
        try:
            return self._run_pdf(source, status, password=password, pages=pages)
        finally:
            _ocr_deadline.reset(token)

    def run_image(self, source: Path) -> OcrResult:
        """OCR one JPEG or PNG. PDF OCR stays on ``run``."""
        status = self._require_ready()
        token = _ocr_deadline.set(time.monotonic() + self.timeout_seconds)
        try:
            frame = _load_ocr_image(source, max_image_pixels=self.max_image_pixels)
            try:
                _check_deadline()
                return self._recognize_frames(status, [(1, frame)])
            finally:
                frame.close()
        finally:
            _ocr_deadline.reset(token)

    def _require_ready(self) -> dict[str, Any]:
        status = self.status()
        if not self.enabled:
            raise EngineUnavailableError("OCR is disabled. Set OCR_ENABLED=true.")
        if not status["available"]:
            raise EngineUnavailableError(_UNAVAILABLE)
        return status

    def _run_pdf(
        self,
        source: Path,
        status: dict[str, Any],
        *,
        password: str | None,
        pages: list[int] | None,
    ) -> OcrResult:
        if status["tesseract"]:
            try:
                recognized = self._recognize_pdf(source, "tesseract", password=password, pages=pages)
                return self._result(recognized, "tesseract", TESSERACT_LIMITS)
            except _PASSTHROUGH_ERRORS:
                raise
            except Exception as exc:
                if not status["rapidocr"]:
                    raise EngineUnavailableError(_UNAVAILABLE) from exc
                logger.warning("Tesseract OCR failed; using built-in RapidOCR. %s", exc)
        recognized = self._recognize_pdf(source, "rapidocr", password=password, pages=pages)
        return self._result(recognized, "rapidocr", RAPIDOCR_LIMITS)

    def _recognize_frames(self, status: dict[str, Any], frames: list[tuple[int, Image.Image]]) -> OcrResult:
        if status["tesseract"]:
            try:
                return self._result(self._ocr_tesseract(frames), "tesseract", TESSERACT_LIMITS)
            except _PASSTHROUGH_ERRORS:
                raise
            except Exception as exc:
                if not status["rapidocr"]:
                    raise EngineUnavailableError(_UNAVAILABLE) from exc
                logger.warning("Tesseract OCR failed; using built-in RapidOCR. %s", exc)
        return self._result(self._ocr_rapidocr(frames), "rapidocr", RAPIDOCR_LIMITS)

    def _recognize_pdf(
        self,
        source: Path,
        engine_name: str,
        *,
        password: str | None,
        pages: list[int] | None,
    ) -> list[OcrPage]:
        recognized: list[OcrPage] = []
        for frame in self._iter_pdf_frames(source, password=password, pages=pages):
            if engine_name == "tesseract":
                recognized.extend(self._ocr_tesseract([frame]))
            else:
                recognized.extend(self._ocr_rapidocr([frame]))
        return recognized

    def _iter_pdf_frames(
        self,
        source: Path,
        *,
        password: str | None,
        pages: list[int] | None,
    ) -> Iterator[tuple[int, Image.Image]]:
        require_pdf(source)
        doc = fitz.open(source.as_posix())
        try:
            if doc.is_encrypted and (not password or not doc.authenticate(password)):
                raise EncryptedPdfError("This PDF is encrypted. Supply the document password to continue.")
            if not pages:
                if doc.page_count > self.max_pages:
                    raise TooManyPagesError(
                        f"Document exceeds the maximum of {self.max_pages} pages.",
                        details={"max_pages": self.max_pages, "page_count": doc.page_count},
                    )
                selected = list(range(1, doc.page_count + 1))
            else:
                selected = validate_pages(pages, doc.page_count)
                if len(selected) > self.max_pages:
                    raise TooManyPagesError(
                        f"Document exceeds the maximum of {self.max_pages} pages.",
                        details={"max_pages": self.max_pages, "page_count": len(selected)},
                    )
            for page_no in selected:
                _check_deadline()
                image = _render_pdf_page(doc.load_page(page_no - 1), max_image_pixels=self.max_image_pixels)
                try:
                    yield page_no, image
                finally:
                    image.close()
        finally:
            doc.close()

    def _ocr_tesseract(self, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        import pytesseract

        results: list[OcrPage] = []
        for page_no, image in frames:
            _check_deadline()
            remaining = _remaining_seconds()
            try:
                if remaining is None:
                    text = pytesseract.image_to_string(image, lang=self.language)
                else:
                    text = pytesseract.image_to_string(image, lang=self.language, timeout=remaining)
            except Exception as exc:
                if type(exc).__name__ == "TesseractError" and "timeout" in str(exc).lower():
                    raise TransientError("OCR timed out.") from exc
                raise
            results.append(self._make_page(page_no, text, "tesseract"))
        return results

    def _ocr_rapidocr(self, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        engine = _get_rapidocr()
        results: list[OcrPage] = []
        for page_no, image in frames:
            _check_deadline()
            with _rapid_lock:
                raw = engine(image, use_cls=False)
            _check_deadline()
            results.append(self._make_page(page_no, texts_from_rapidocr(raw), "rapidocr"))
        return results

    def _make_page(self, page_no: int, text: str, engine_name: str) -> OcrPage:
        cleaned = text.strip()
        warnings = [] if cleaned else [_EMPTY_PAGE_WARNING]
        return OcrPage(
            page=page_no,
            text=cleaned,
            processing_method="ocr",
            engine=engine_name,
            confidence=None,
            warnings=warnings,
        )

    def _result(self, pages: list[OcrPage], engine_name: str, limitations: list[str]) -> OcrResult:
        return OcrResult(
            pages=pages,
            engine=engine_name,
            available=True,
            limitations=list(limitations),
            warnings=[],
        )


def _load_ocr_image(source: Path, *, max_image_pixels: int) -> Image.Image:
    kind = sniff_file(source)
    if kind.mime not in _IMAGE_MIMES:
        raise UnsupportedFormatError("OCR image input accepts JPEG and PNG files.")
    try:
        with Image.open(source) as image:
            image.load()
            _guard_pixels(image, max_image_pixels)
            frame = image.convert("RGB")
            frame.load()
            return frame
    except Image.DecompressionBombError as exc:
        raise FileTooLargeError("Image exceeds the maximum pixel count.") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidFileError("The image could not be read.") from exc


def _guard_pixels(image: Image.Image, max_image_pixels: int) -> None:
    width, height = image.size
    if width * height > max_image_pixels:
        raise FileTooLargeError("Image exceeds the maximum pixel count.")
