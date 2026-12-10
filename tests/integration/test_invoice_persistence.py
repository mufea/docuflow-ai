from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData
from docuflow.models import CreditLedger, Document, InvoiceLineItem, InvoiceRecord, User
from docuflow.security.passwords import hash_password
from docuflow.services.invoices import InvoicePersistenceService

pytestmark = pytest.mark.integration


def _document(session: Session, user: User) -> Document:
    document = Document(
        user_id=user.id,
        original_filename="invoice.pdf",
        content_type="application/pdf",
        kind="pdf",
        byte_size=64,
        page_count=1,
        storage_key=f"{user.id}/{uuid.uuid4().hex}.pdf",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        origin="upload",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
    )
    session.add(document)
    session.commit()
    return document


def _result(document: Document) -> InvoiceReadResult:
    raw_parsed = {
        "document_type": "invoice",
        "document_number": "INV-9",
        "vendor": {"name": "Acme", "tax_id": None, "address": None},
        "customer": {"name": None, "tax_id": None, "address": None},
        "document_date": "2026-12-10",
        "due_date": None,
        "currency": "USD",
        "tax_treatment": "inclusive",
        "subtotal": None,
        "discount": None,
        "tax": None,
        "shipping": None,
        "total": "12.50",
        "amount_paid": None,
        "balance_due": None,
        "line_items": [
            {
                "description": None,
                "sku": None,
                "quantity": None,
                "unit": None,
                "unit_price": None,
                "discount": None,
                "tax": None,
                "amount": None,
                "source_page": 1,
            }
        ],
        "payment": {"method": None, "reference": None, "paid_at": None, "terms": None},
        "notes": None,
    }
    invoice = InvoiceData(
        document_id=document.id,
        document_type="invoice",
        source_type="digital_pdf",
        document_number="INV-9",
        vendor={"name": "Acme"},
        currency="USD",
        total=Decimal("12.50"),
        line_items=[{"description": None, "source_page": 1}],
        extraction={"provider": "mock", "model": "mock-model", "source_pages": [1], "confidence_level": None},
    )
    return InvoiceReadResult(
        raw_parsed=raw_parsed,
        invoice=invoice,
        page_sources=[{"page": 1, "text": "page body", "processing_method": "ocr"}],
        fingerprint=None,
    )


def test_postgres_persist_preserves_decimals_nulls_and_idempotency(pg_session: Session) -> None:
    owner = pg_session.scalar(select(User).where(User.email == "pg@example.com"))
    assert owner is not None
    other = User(email="other@example.com", password_hash=hash_password("super-secret-1"), name="Other")
    pg_session.add(other)
    pg_session.commit()
    document = _document(pg_session, owner)
    service = InvoicePersistenceService(pg_session)
    batch = service.create_batch(owner, document_ids=[document.id], idempotency_key="pg-batch", options={"lane": "a"})

    record = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    repeated = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    same_batch = service.create_batch(
        owner,
        document_ids=[document.id],
        idempotency_key="pg-batch",
        options={"lane": "a"},
    )

    assert repeated.id == record.id
    assert same_batch.id == batch.id
    assert record.total == Decimal("12.50")
    assert record.subtotal is None
    assert record.tax is None
    assert record.confidence_level is None
    line = pg_session.scalar(select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id))
    assert line is not None
    assert line.description == ""
    assert line.amount is None
    assert record.extraction_snapshot["tax_treatment"] == "inclusive"
    assert record.extraction_snapshot["page_sources"] == [{"page": 1, "processing_method": "ocr"}]
    assert "text" not in record.extraction_snapshot["page_sources"][0]
    assert pg_session.scalar(select(func.count()).select_from(InvoiceRecord)) == 1
    assert pg_session.scalar(select(func.count()).select_from(CreditLedger)) == 0
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12
    pg_session.refresh(batch)
    assert batch.processed_documents == 1
    assert batch.status == "completed"
