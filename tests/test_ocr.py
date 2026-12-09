from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from docuflow.exceptions import (
    EncryptedPdfError,
    EngineUnavailableError,
    FileTooLargeError,
    InvalidFileError,
    TooManyPagesError,
    TransientError,
    UnsupportedFormatError,
)
from docuflow.ocr.engine import OcrEngine, OcrPage, builtin_ocr_available, texts_from_rapidocr
from tests.conftest import register_and_login
from tests.pdf.conftest import write_scanned_text_pdf, write_text_pdf


def test_ocr_status_available_without_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: None)
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)
    status = OcrEngine().status()
    assert status["enabled"] is True
    assert status["tesseract"] is False
    assert status["rapidocr"] is True
    assert status["available"] is True
    assert status["engine"] == "rapidocr"


def test_ocr_disabled_keeps_flag_contract(tmp_path: Path) -> None:
    engine = OcrEngine(enabled=False)
    status = engine.status()
    assert status["enabled"] is False
    assert status["available"] is False
    with pytest.raises(EngineUnavailableError, match="OCR_ENABLED=true"):
        engine.run(tmp_path / "unused.pdf")


def test_ocr_prefers_tesseract_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: "/usr/bin/tesseract")
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_tesseract",
        lambda self, frames: [OcrPage(page=frames[0][0], text="TESSERACT HIT")],
    )
    source = write_scanned_text_pdf(tmp_path / "scan.pdf")
    result = OcrEngine().run(source)
    assert result.engine == "tesseract"
    assert result.available is True
    assert result.pages[0].text == "TESSERACT HIT"


def test_ocr_falls_back_when_tesseract_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: "/usr/bin/tesseract")
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)

    def boom(self: OcrEngine, frames: list) -> list[OcrPage]:
        raise RuntimeError("tesseract missing at runtime")

    monkeypatch.setattr(OcrEngine, "_ocr_tesseract", boom)
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_rapidocr",
        lambda self, frames: [OcrPage(page=frames[0][0], text="RAPID HIT")],
    )
    source = write_scanned_text_pdf(tmp_path / "scan.pdf")
    result = OcrEngine().run(source)
    assert result.engine == "rapidocr"
    assert "RapidOCR" in result.limitations[0]
    assert result.pages[0].text == "RAPID HIT"


def test_ocr_encrypted_requires_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: None)
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_rapidocr",
        lambda self, frames: [OcrPage(page=frames[0][0], text="ok")],
    )
    source = write_text_pdf(tmp_path / "secret.pdf", ["hidden"], password="correct-horse")
    with pytest.raises(EncryptedPdfError):
        OcrEngine().run(source)
    result = OcrEngine().run(source, password="correct-horse")
    assert result.available is True
    assert result.pages[0].page == 1
    assert result.pages[0].text == "ok"


def test_texts_from_rapidocr_shapes() -> None:
    class Output:
        txts = ("Hello", "World")

    assert texts_from_rapidocr(Output()) == "Hello\nWorld"
    assert texts_from_rapidocr([[[(0, 0), (1, 0), (1, 1), (0, 1)], "INVOICE", 0.99]]) == "INVOICE"
    assert texts_from_rapidocr(([[None, "48291", 0.8]], 0.12)) == "48291"
    assert texts_from_rapidocr(None) == ""


@pytest.mark.slow
def test_ocr_reads_image_only_pdf_without_tesseract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not builtin_ocr_available():
        pytest.skip("RapidOCR ONNX is not installed")
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: None)
    source = write_scanned_text_pdf(tmp_path / "invoice.pdf", "INVOICE 48291")
    result = OcrEngine().run(source)
    blob = " ".join(page.text for page in result.pages).upper()
    assert result.engine == "rapidocr"
    assert result.available is True
    assert "INVOICE" in blob
    assert "48291" in blob.replace(" ", "")


def _png(path: Path, size: tuple[int, int] = (8, 8)) -> Path:
    Image.new("RGB", size, (255, 255, 255)).save(path, format="PNG")
    return path


def _jpeg(path: Path) -> Path:
    Image.new("RGB", (8, 8), (240, 240, 240)).save(path, format="JPEG")
    return path


def _ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: None)
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)


def test_both_ocr_engines_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: None)
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: False)
    source = write_text_pdf(tmp_path / "one.pdf", ["page"])
    with pytest.raises(EngineUnavailableError):
        OcrEngine().run(source)


def test_jpeg_and_png_use_image_ocr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)
    seen: list[int] = []

    def recognize(self: OcrEngine, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        assert len(frames) == 1
        seen.append(frames[0][0])
        return [OcrPage(page=frames[0][0], text="IMG TOKEN")]

    monkeypatch.setattr(OcrEngine, "_ocr_rapidocr", recognize)
    png = OcrEngine().run_image(_png(tmp_path / "page.png"))
    jpeg = OcrEngine().run_image(_jpeg(tmp_path / "page.jpg"))
    assert png.pages[0].page == 1
    assert png.pages[0].text == "IMG TOKEN"
    assert png.pages[0].confidence is None
    assert png.pages[0].processing_method == "ocr"
    assert jpeg.pages[0].text == "IMG TOKEN"
    assert seen == [1, 1]


def test_image_signature_and_corrupt_bytes_fail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    forged = tmp_path / "notes.png"
    forged.write_bytes(b"this is not an image")
    corrupt = tmp_path / "broken.jpg"
    corrupt.write_bytes(b"\xff\xd8\xff not-a-jpeg")
    gif = tmp_path / "anim.gif"
    Image.new("RGB", (4, 4)).save(gif, format="GIF")
    with pytest.raises(InvalidFileError):
        OcrEngine().run_image(empty)
    with pytest.raises(UnsupportedFormatError):
        OcrEngine().run_image(forged)
    with pytest.raises(InvalidFileError):
        OcrEngine().run_image(corrupt)
    with pytest.raises(UnsupportedFormatError):
        OcrEngine().run_image(gif)


def test_image_pixel_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)
    source = _png(tmp_path / "wide.png", size=(8, 8))
    with pytest.raises(FileTooLargeError):
        OcrEngine(max_image_pixels=10).run_image(source)


def test_pdf_ocr_is_incremental_and_keeps_page_numbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)
    opened: list[Image.Image] = []

    def recognize(self: OcrEngine, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        assert len(frames) == 1
        opened.append(frames[0][1])
        return [OcrPage(page=frames[0][0], text=f"page-{frames[0][0]}")]

    def eager_raster(*args: object, **kwargs: object) -> list[tuple[int, Image.Image]]:
        raise AssertionError("eager raster was used")

    monkeypatch.setattr(OcrEngine, "_ocr_rapidocr", recognize)
    monkeypatch.setattr("docuflow.ocr.engine.rasterize_pdf_pages", eager_raster)
    source = write_text_pdf(tmp_path / "two.pdf", ["one", "two"])
    result = OcrEngine().run(source)
    assert [item.page for item in result.pages] == [1, 2]
    assert [item.text for item in result.pages] == ["page-1", "page-2"]
    assert all(item.confidence is None for item in result.pages)
    assert opened
    for image in opened:
        with pytest.raises(ValueError, match="closed"):
            image.load()


def test_timeout_stops_before_ocr_and_does_not_fall_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: "/usr/bin/tesseract")
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)
    called = {"rapid": False}

    def rapid(self: OcrEngine, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        called["rapid"] = True
        return [OcrPage(page=1, text="should-not-run")]

    monkeypatch.setattr(OcrEngine, "_ocr_rapidocr", rapid)
    source = write_text_pdf(tmp_path / "one.pdf", ["page"])
    with pytest.raises(TransientError, match="timed out"):
        OcrEngine(timeout_seconds=0).run(source)
    assert called["rapid"] is False


def test_tesseract_timeout_is_not_a_rapidocr_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docuflow.ocr.engine.find_tesseract", lambda: "/usr/bin/tesseract")
    monkeypatch.setattr("docuflow.ocr.engine.builtin_ocr_available", lambda: True)

    def explode(self: OcrEngine, frames: list[tuple[int, Image.Image]]) -> list[OcrPage]:
        raise TransientError("OCR timed out.")

    monkeypatch.setattr(OcrEngine, "_ocr_tesseract", explode)
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_rapidocr",
        lambda self, frames: (_ for _ in ()).throw(AssertionError("fallback")),
    )
    source = write_text_pdf(tmp_path / "one.pdf", ["page"])
    with pytest.raises(TransientError):
        OcrEngine().run(source)


def test_confidence_stays_null_when_rapidocr_returns_scores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)

    class _Output:
        txts = ("",)
        scores = (0.99,)

    monkeypatch.setattr("docuflow.ocr.engine._get_rapidocr", lambda: (lambda image, use_cls=False: _Output()))
    result = OcrEngine().run_image(_png(tmp_path / "blank.png"))
    assert result.pages[0].text == ""
    assert result.pages[0].confidence is None
    assert result.pages[0].warnings == ["No text was recognized on this page."]


def test_tesseract_receives_remaining_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from docuflow.ocr.engine import _ocr_deadline

    captured: dict[str, int | None] = {}

    def fake_image_to_string(image: Image.Image, lang: str = "eng", timeout: int | None = None) -> str:
        captured["timeout"] = timeout
        return "ok"

    monkeypatch.setattr("pytesseract.image_to_string", fake_image_to_string)
    image = Image.new("RGB", (4, 4))
    token = _ocr_deadline.set(time.monotonic() + 30)
    try:
        OcrEngine()._ocr_tesseract([(1, image)])
    finally:
        _ocr_deadline.reset(token)
    assert captured["timeout"] is not None
    assert 1 <= captured["timeout"] <= 30


def test_ocr_logs_omit_page_text_and_passwords(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _ready(monkeypatch)
    secret = "TOKEN-DO-NOT-LOG-991"
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_rapidocr",
        lambda self, frames: [OcrPage(page=frames[0][0], text=secret)],
    )
    source = write_text_pdf(tmp_path / "secret.pdf", ["hidden"], password="correct-horse")
    caplog.set_level(logging.DEBUG)
    with pytest.raises(EncryptedPdfError):
        OcrEngine().run(source)
    opened = write_text_pdf(tmp_path / "open.pdf", ["visible"])
    OcrEngine().run(opened)
    assert secret not in caplog.text
    assert "correct-horse" not in caplog.text


def test_page_limit_and_png_job(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ready(monkeypatch)
    monkeypatch.setattr(
        OcrEngine,
        "_ocr_rapidocr",
        lambda self, frames: [OcrPage(page=frames[0][0], text="PNG TOKEN", confidence=0.42)],
    )
    source = write_text_pdf(tmp_path / "two.pdf", ["one", "two"])
    with pytest.raises(TooManyPagesError):
        OcrEngine(max_pages=1).run(source)

    session = register_and_login(client)
    csrf = session["csrf"]
    image = _png(tmp_path / "receipt.png")
    with image.open("rb") as handle:
        uploaded = client.post(
            "/v1/documents",
            files={"file": ("receipt.pdf", handle, "application/pdf")},
            headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
        )
    assert uploaded.status_code == 200, uploaded.text
    created = client.post(
        "/v1/jobs",
        json={"operation": "ocr", "document_ids": [uploaded.json()["id"]]},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert created.status_code == 200, created.text
    deadline = __import__("time").time() + 15
    job = created.json()
    while job["status"] not in {"completed", "failed", "cancelled"} and __import__("time").time() < deadline:
        job = client.get(f"/v1/jobs/{job['id']}").json()
    assert job["status"] == "completed", job
    payload = job["result_payload"]
    assert payload["source_kind"] == "image"
    assert payload["schema_version"] == "1"
    assert payload["pages"][0]["text"] == "PNG TOKEN"
    assert payload["pages"][0]["confidence"] is None
    assert payload["pages"][0]["page"] == 1


def test_gif_ocr_job_fails_and_releases_reservation(client: TestClient, tmp_path: Path) -> None:
    session = register_and_login(client)
    csrf = session["csrf"]
    gif = tmp_path / "scan.gif"
    Image.new("RGB", (8, 8), (10, 10, 10)).save(gif, format="GIF")
    with gif.open("rb") as handle:
        uploaded = client.post(
            "/v1/documents",
            files={"file": (gif.name, handle, "image/gif")},
            headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
        )
    assert uploaded.status_code == 200, uploaded.text
    created = client.post(
        "/v1/jobs",
        json={"operation": "ocr", "document_ids": [uploaded.json()["id"]]},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert created.status_code == 200, created.text
    deadline = __import__("time").time() + 15
    job = created.json()
    while job["status"] not in {"completed", "failed", "cancelled"} and __import__("time").time() < deadline:
        job = client.get(f"/v1/jobs/{job['id']}").json()
    assert job["status"] == "failed", job
    assert job["error_code"] == "unsupported_format"
    me = client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["credits_reserved"] == 0
    assert me.json()["credits_available"] == 50
