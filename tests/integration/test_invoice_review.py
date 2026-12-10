from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.exceptions import ConflictError
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData
from docuflow.models import CreditLedger, Document, InvoiceReview, User
from docuflow.services.invoice_review import InvoiceReviewService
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
    invoice = InvoiceData(
        document_id=document.id,
        document_type="invoice",
        source_type="digital_pdf",
        document_number="INV-9",
        vendor={"name": "Acme"},
        currency="USD",
        subtotal=Decimal("10.00"),
        discount=Decimal("0.00"),
        tax=Decimal("0.00"),
        shipping=Decimal("0.00"),
        total=Decimal("10.00"),
        extraction={"provider": "mock", "model": "mock-model", "source_pages": [1], "confidence_level": None},
    )
    raw_parsed = {
        "document_type": "invoice",
        "document_number": "INV-9",
        "vendor": {"name": "Acme", "tax_id": None, "address": None},
        "customer": {"name": None, "tax_id": None, "address": None},
        "document_date": None,
        "due_date": None,
        "currency": "USD",
        "tax_treatment": "exclusive",
        "subtotal": "10.00",
        "discount": "0.00",
        "tax": "0.00",
        "shipping": "0.00",
        "total": "10.00",
        "amount_paid": None,
        "balance_due": None,
        "line_items": [],
        "payment": {"method": None, "reference": None, "paid_at": None, "terms": None},
        "notes": None,
    }
    return InvoiceReadResult(raw_parsed=raw_parsed, invoice=invoice, page_sources=[], fingerprint=None)


def test_concurrent_corrections_commit_once_on_postgres(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    owner = pg_session.scalar(select(User).where(User.email == "pg@example.com"))
    assert owner is not None
    document = _document(pg_session, owner)
    persistence = InvoicePersistenceService(pg_session)
    batch = persistence.create_batch(owner, document_ids=[document.id])
    record = persistence.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    snapshot = dict(record.extraction_snapshot)
    invoice_id = record.id
    owner_id = owner.id

    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt() -> None:
        db = pg_session_factory()
        try:
            user = db.get(User, owner_id)
            assert user is not None
            try:
                InvoiceReviewService(db).correct(
                    user, invoice_id=invoice_id, expected_version=1, changes={"notes": "race"}
                )
                result = "committed"
            except ConflictError:
                result = "conflict"
            with lock:
                outcomes.append(result)
        finally:
            db.close()

    threads = [threading.Thread(target=attempt), threading.Thread(target=attempt)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    pg_session.refresh(record)
    reviews = pg_session.scalar(
        select(func.count()).select_from(InvoiceReview).where(InvoiceReview.invoice_id == invoice_id)
    )
    assert sorted(outcomes) == ["committed", "conflict"]
    assert record.version == 2
    assert record.review_status == "corrected"
    assert record.notes == "race"
    assert record.extraction_snapshot == snapshot
    assert reviews == 1
    assert pg_session.scalar(select(func.count()).select_from(CreditLedger)) == 0
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12
