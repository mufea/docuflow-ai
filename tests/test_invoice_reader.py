from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from docuflow.ai.providers import AIResponse
from docuflow.exceptions import ValidationError
from docuflow.invoices.reader import read_invoice
from docuflow.ocr.engine import OcrPage, OcrResult
from docuflow.pdf.engine import PdfEngine
from tests.pdf.conftest import write_image_pdf, write_text_pdf


class FakeAIProvider:
    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, instruction, chunks, schema=None) -> AIResponse:
        self.calls += 1
        assert schema is not None
        assert all(chunk.text for chunk in chunks)
        payload = {
            "document_type": "invoice",
            "document_number": "INV-100",
            "vendor": {"name": "Example Vendor", "tax_id": None, "address": None},
            "customer": {"name": None, "tax_id": None, "address": None},
            "document_date": "2026-12-10",
            "due_date": None,
            "currency": "USD",
            "tax_treatment": "exclusive",
            "subtotal": "100.00",
            "discount": "0.00",
            "tax": "10.00",
            "shipping": "0.00",
            "total": "110.00",
            "amount_paid": "100.00",
            "balance_due": "10.00",
            "line_items": [],
            "payment": {"method": None, "reference": None, "paid_at": None, "terms": None},
            "notes": None,
        }
        return AIResponse(
            text=json.dumps(payload),
            citations=[],
            provider=self.name,
            model="fake-model",
            raw={"id": "fake-response"},
        )


class FakeOcrEngine:
    def __init__(self, text: str = "OCR invoice body text " * 5) -> None:
        self.text = text
        self.pdf_calls: list[list[int] | None] = []
        self.image_calls = 0

    def run(self, source: Path, *, password=None, pages=None) -> OcrResult:
        self.pdf_calls.append(pages)
        selected = pages or [1]
        return OcrResult(
            pages=[OcrPage(page=page, text=self.text, engine="fake-ocr") for page in selected],
            engine="fake-ocr",
            available=True,
            limitations=[],
        )

    def run_image(self, source: Path) -> OcrResult:
        self.image_calls += 1
        return OcrResult(
            pages=[OcrPage(page=1, text=self.text, engine="fake-ocr")],
            engine="fake-ocr",
            available=True,
            limitations=[],
        )


def test_digital_pdf_uses_native_text_without_ocr(tmp_path: Path) -> None:
    source = write_text_pdf(tmp_path / "digital.pdf", ["INVOICE " + "body text " * 12])
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    result = read_invoice(
        source,
        document_id="doc-1",
        user_id="user-1",
        ai_provider=ai,
        ocr_engine=ocr,
        pdf_engine=PdfEngine(),
    )

    assert result.invoice.source_type == "digital_pdf"
    assert ocr.pdf_calls == []
    assert ai.calls == 1
    assert result.invoice.extraction.source_pages == [1]
    assert result.invoice.extraction.confidence_level is None
    assert result.page_sources[0]["processing_method"] == "native_text"


def test_scanned_pdf_uses_ocr(tmp_path: Path) -> None:
    source = write_image_pdf(tmp_path / "scanned.pdf")
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    result = read_invoice(
        source,
        document_id="doc-2",
        user_id="user-1",
        ai_provider=ai,
        ocr_engine=ocr,
        pdf_engine=PdfEngine(),
    )

    assert result.invoice.source_type == "scanned_pdf"
    assert ocr.pdf_calls == [[1]]
    assert result.page_sources[0]["processing_method"] == "ocr"


def test_image_uses_direct_image_ocr(tmp_path: Path) -> None:
    source = tmp_path / "receipt.png"
    Image.new("RGB", (200, 100), "white").save(source)
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    result = read_invoice(
        source,
        document_id="doc-3",
        user_id="user-1",
        ai_provider=ai,
        ocr_engine=ocr,
        pdf_engine=PdfEngine(),
    )

    assert result.invoice.source_type == "image"
    assert ocr.image_calls == 1
    assert result.page_sources[0]["processing_method"] == "ocr"


def test_empty_pdf_skips_provider_and_ocr(tmp_path: Path) -> None:
    import fitz

    source = tmp_path / "blank.pdf"
    document = fitz.open()
    document.new_page(width=300, height=400)
    document.save(source)
    document.close()
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    with pytest.raises(ValidationError, match="AI provider was not called"):
        read_invoice(
            source,
            document_id="doc-4",
            user_id="user-1",
            ai_provider=ai,
            ocr_engine=ocr,
            pdf_engine=PdfEngine(),
        )

    assert ai.calls == 0
    assert ocr.pdf_calls == []


def test_mixed_pdf_retains_page_processing_methods(tmp_path: Path) -> None:
    import fitz

    image_path = tmp_path / "page.png"
    Image.new("RGB", (300, 200), "white").save(image_path)
    source = tmp_path / "mixed.pdf"
    document = fitz.open()
    native = document.new_page(width=595, height=842)
    native.insert_text((72, 150), "INVOICE " + "native body text " * 8, fontsize=12)
    scanned = document.new_page(width=595, height=842)
    scanned.insert_image(scanned.rect, filename=image_path.as_posix())
    document.save(source)
    document.close()
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    result = read_invoice(
        source,
        document_id="doc-5",
        user_id="user-1",
        ai_provider=ai,
        ocr_engine=ocr,
        pdf_engine=PdfEngine(),
    )

    assert result.invoice.source_type == "mixed_pdf"
    assert result.page_sources[0]["processing_method"] == "native_text"
    assert result.page_sources[1]["processing_method"] == "ocr"
    assert ocr.pdf_calls == [[2]]



def test_header_only_text_does_not_classify_pdf_as_digital(tmp_path: Path) -> None:
    import fitz

    source = tmp_path / "header-only.pdf"
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 35), "HEADER ONLY " + "repeated header content " * 5, fontsize=10)
    document.save(source)
    document.close()
    ai = FakeAIProvider()
    ocr = FakeOcrEngine()

    result = read_invoice(
        source,
        document_id="doc-header",
        user_id="user-1",
        ai_provider=ai,
        ocr_engine=ocr,
        pdf_engine=PdfEngine(),
    )

    assert result.invoice.source_type == "scanned_pdf"
    assert result.page_sources[0]["processing_method"] == "ocr"
    assert ocr.pdf_calls == [[1]]
