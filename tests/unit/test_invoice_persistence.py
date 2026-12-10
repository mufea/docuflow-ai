from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.db import Base
from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.invoices.financial import duplicate_fingerprint
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData, InvoiceLineItemData
from docuflow.models import CreditLedger, Document, InvoiceLineItem, InvoiceRecord, InvoiceReview, User
from docuflow.security.passwords import hash_password
from docuflow.services.invoices import InvoicePersistenceService


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()


def _user(session: Session, email: str, *, role: str = "user") -> User:
    user = User(email=email, password_hash=hash_password("super-secret-1"), name="Owner", role=role)
    session.add(user)
    session.commit()
    return user


def _document(session: Session, user: User, filename: str = "invoice.pdf") -> Document:
    document = Document(
        user_id=user.id,
        original_filename=filename,
        content_type="application/pdf",
        kind="pdf",
        byte_size=128,
        page_count=1,
        storage_key=f"{user.id}/{uuid.uuid4().hex}.pdf",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        origin="upload",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
    )
    session.add(document)
    session.commit()
    return document


def _result(
    document: Document,
    *,
    tax_treatment: str | None = "exclusive",
    total: str = "12.50",
    description: str | None = "Widget",
    document_number: str | None = "INV-1",
    vendor: str | None = "Example Vendor",
    currency: str | None = "USD",
    document_date: date | None = date(2026, 12, 10),
    confidence_level: str | None = None,
    fingerprint: str | None = "fingerprint-1",
) -> InvoiceReadResult:
    raw_parsed = {
        "document_type": "invoice",
        "document_number": document_number,
        "vendor": {"name": vendor, "tax_id": None, "address": None},
        "customer": {"name": None, "tax_id": None, "address": None},
        "document_date": document_date.isoformat() if document_date else None,
        "due_date": None,
        "currency": currency,
        "tax_treatment": tax_treatment,
        "subtotal": "10.00",
        "discount": "0.00",
        "tax": "2.50",
        "shipping": "0.00",
        "total": total,
        "amount_paid": None,
        "balance_due": None,
        "line_items": [
            {
                "description": description,
                "sku": None,
                "quantity": "1",
                "unit": None,
                "unit_price": "10.00",
                "discount": "0.00",
                "tax": "2.50",
                "amount": total,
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
        document_number=document_number,
        vendor={"name": vendor},
        document_date=document_date,
        currency=currency,
        subtotal=Decimal("10.00"),
        discount=Decimal("0.00"),
        tax=Decimal("2.50"),
        shipping=Decimal("0.00"),
        total=Decimal(total),
        line_items=[
            InvoiceLineItemData(
                description=description,
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
                discount=Decimal("0.00"),
                tax=Decimal("2.50"),
                amount=Decimal(total),
                source_page=1,
            )
        ],
        extraction={
            "provider": "mock",
            "model": "mock-model",
            "source_pages": [1],
            "confidence_level": confidence_level,
        },
    )
    return InvoiceReadResult(
        raw_parsed=raw_parsed,
        invoice=invoice,
        page_sources=[{"page": 1, "text": "secret page text", "processing_method": "native_text"}],
        fingerprint=fingerprint,
    )


def test_persist_writes_invoice_lines_and_snapshot_together(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id], idempotency_key="batch-1")

    record = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))

    lines = list(session.scalars(select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id)))
    assert record.user_id == owner.id
    assert record.batch_id == batch.id
    assert record.document_id == document.id
    assert record.total == Decimal("12.50")
    assert record.subtotal == Decimal("10.00")
    assert record.amount_paid is None
    assert record.confidence_level is None
    assert record.review_status == "pending"
    assert record.version == 1
    assert len(lines) == 1
    assert lines[0].position == 0
    assert lines[0].description == "Widget"
    assert lines[0].amount == Decimal("12.50")
    snapshot = record.extraction_snapshot
    assert snapshot["raw_parsed"]["tax_treatment"] == "exclusive"
    assert snapshot["tax_treatment"] == "exclusive"
    assert snapshot["fingerprint"] == "fingerprint-1"
    assert snapshot["page_sources"] == [{"page": 1, "processing_method": "native_text"}]
    assert "text" not in snapshot["page_sources"][0]
    assert snapshot["invoice"]["document_id"] == document.id
    assert snapshot["invoice"]["total"] == "12.50"
    assert snapshot["invoice"]["id"] is None
    assert session.scalar(select(func.count()).select_from(InvoiceReview)) == 0
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 0
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12
    session.refresh(batch)
    assert batch.status == "completed"
    assert batch.processed_documents == 1
    assert batch.failed_documents == 0


def test_null_line_description_is_stored_as_empty_string(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id])
    result = _result(
        document,
        description=None,
        fingerprint=None,
        document_number=None,
        vendor=None,
        tax_treatment=None,
    )

    record = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=result)

    line = session.scalar(select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id))
    assert line is not None
    assert line.description == ""
    assert record.extraction_snapshot["tax_treatment"] is None


def test_repeated_persist_returns_the_original_snapshot(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id], idempotency_key="same")
    first = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    original_snapshot = dict(first.extraction_snapshot)

    second = service.persist_extraction(
        owner,
        batch_id=batch.id,
        document_id=document.id,
        result=_result(document, tax_treatment="inclusive", total="99.00"),
    )

    assert second.id == first.id
    assert second.extraction_snapshot == original_snapshot
    assert second.total == Decimal("12.50")
    session.refresh(batch)
    assert batch.processed_documents == 1
    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 1
    assert session.scalar(select(func.count()).select_from(InvoiceLineItem)) == 1


def test_unique_conflict_after_a_missed_lookup_does_not_duplicate_or_recount(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id])
    first = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    real_lookup = service._existing_record
    calls = {"count": 0}

    def hide_once(batch_id: str, document_id: str):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return real_lookup(batch_id, document_id)

    service._existing_record = hide_once  # type: ignore[method-assign]
    second = service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))

    assert second.id == first.id
    session.refresh(batch)
    assert batch.processed_documents == 1
    assert session.scalar(select(func.count()).select_from(InvoiceLineItem)) == 1


def test_flush_failure_rolls_back_invoice_and_line_items(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id])
    original_flush = session.flush

    def fail_flush(*args, **kwargs):
        raise RuntimeError("forced persistence failure")

    session.flush = fail_flush  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="forced persistence failure"):
        service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))
    session.flush = original_flush  # type: ignore[method-assign]

    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 0
    assert session.scalar(select(func.count()).select_from(InvoiceLineItem)) == 0
    session.refresh(batch)
    assert batch.processed_documents == 0
    assert batch.status == "queued"


def test_batch_idempotency_matches_the_same_request_and_conflicts_otherwise(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    first_document = _document(session, owner, "one.pdf")
    second_document = _document(session, owner, "two.pdf")
    service = InvoicePersistenceService(session)

    created = service.create_batch(
        owner,
        document_ids=[second_document.id, first_document.id],
        idempotency_key="key-1",
        options={"source": "upload"},
    )
    repeated = service.create_batch(
        owner,
        document_ids=[first_document.id, second_document.id],
        idempotency_key="key-1",
        options={"source": "upload"},
    )
    assert repeated.id == created.id

    with pytest.raises(ConflictError):
        service.create_batch(
            owner,
            document_ids=[first_document.id],
            idempotency_key="key-1",
            options={"source": "upload"},
        )
    with pytest.raises(ConflictError):
        service.create_batch(
            owner,
            document_ids=[first_document.id, second_document.id],
            idempotency_key="key-1",
            options={"source": "other"},
        )

    null_one = service.create_batch(owner, document_ids=[first_document.id])
    null_two = service.create_batch(owner, document_ids=[first_document.id])
    assert null_one.id != null_two.id


def test_ownership_is_enforced_for_batch_and_document(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    other = _user(session, "other@example.com", role="admin")
    document = _document(session, owner)
    foreign_document = _document(session, other)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id])

    with pytest.raises(NotFoundError):
        service.persist_extraction(other, batch_id=batch.id, document_id=document.id, result=_result(document))
    with pytest.raises(NotFoundError):
        service.create_batch(owner, document_ids=[foreign_document.id])
    with pytest.raises(NotFoundError):
        service.persist_extraction(
            owner,
            batch_id=batch.id,
            document_id=foreign_document.id,
            result=_result(foreign_document),
        )

    outsider = _document(session, owner, "outside.pdf")
    with pytest.raises(ValidationError):
        service.persist_extraction(owner, batch_id=batch.id, document_id=outsider.id, result=_result(outsider))

    document.deleted_at = datetime.now(UTC)
    session.commit()
    with pytest.raises(NotFoundError):
        service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=_result(document))


def test_duplicate_fingerprint_warns_without_changing_the_original_snapshot(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    first_document = _document(session, owner, "one.pdf")
    second_document = _document(session, owner, "two.pdf")
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[first_document.id, second_document.id])
    fingerprint = duplicate_fingerprint(
        user_id=owner.id,
        vendor_name="Example Vendor",
        document_number="INV-1",
        document_date=date(2026, 12, 10),
        currency="USD",
        total=Decimal("12.50"),
    )
    assert fingerprint is not None
    first = service.persist_extraction(
        owner,
        batch_id=batch.id,
        document_id=first_document.id,
        result=_result(first_document, fingerprint=fingerprint),
    )
    second = service.persist_extraction(
        owner,
        batch_id=batch.id,
        document_id=second_document.id,
        result=_result(second_document, fingerprint=fingerprint),
    )

    assert first.validation_status == "not_checked"
    assert second.validation_status == "warning"
    assert any(item["code"] == "possible_duplicate" for item in second.validation_warnings)
    snapshot_warnings = second.extraction_snapshot["invoice"]["validation"]["warnings"]
    assert all(item["code"] != "possible_duplicate" for item in snapshot_warnings)
    session.refresh(first)
    assert first.validation_warnings == []
    session.refresh(batch)
    assert batch.processed_documents == 2
    assert batch.status == "completed"


def test_document_failure_does_not_leave_an_invoice(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    succeeded = _document(session, owner, "ok.pdf")
    failed = _document(session, owner, "bad.pdf")
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[succeeded.id, failed.id])
    service.persist_extraction(owner, batch_id=batch.id, document_id=succeeded.id, result=_result(succeeded))
    recorded = service.record_document_failure(owner, batch_id=batch.id, document_id=failed.id)
    again = service.record_document_failure(owner, batch_id=batch.id, document_id=failed.id)

    assert again.id == recorded.id
    assert recorded.processed_documents == 1
    assert recorded.failed_documents == 1
    assert recorded.status == "failed"
    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 1
    with pytest.raises(ConflictError):
        service.persist_extraction(owner, batch_id=batch.id, document_id=failed.id, result=_result(failed))
    with pytest.raises(ConflictError):
        service.record_document_failure(owner, batch_id=batch.id, document_id=succeeded.id)


def test_invalid_raw_parsed_writes_nothing(session: Session) -> None:
    owner = _user(session, "owner@example.com")
    document = _document(session, owner)
    service = InvoicePersistenceService(session)
    batch = service.create_batch(owner, document_ids=[document.id])
    result = _result(document)
    result = InvoiceReadResult(
        raw_parsed=["not-an-object"],
        invoice=result.invoice,
        page_sources=result.page_sources,
        fingerprint=result.fingerprint,
    )

    with pytest.raises(ValidationError):
        service.persist_extraction(owner, batch_id=batch.id, document_id=document.id, result=result)

    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 0
    session.refresh(batch)
    assert batch.processed_documents == 0
