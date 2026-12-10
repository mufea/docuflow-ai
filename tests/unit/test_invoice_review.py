from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.db import Base
from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData, InvoiceLineItemData
from docuflow.models import CreditLedger, Document, InvoiceLineItem, InvoiceRecord, InvoiceReview, User
from docuflow.security.passwords import hash_password
from docuflow.services.invoice_review import InvoiceReviewService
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


def _result(document: Document) -> InvoiceReadResult:
    raw_parsed = {
        "document_type": "invoice",
        "document_number": "INV-1",
        "vendor": {"name": "Example Vendor", "tax_id": None, "address": None},
        "customer": {"name": None, "tax_id": None, "address": None},
        "document_date": "2026-12-10",
        "due_date": None,
        "currency": "USD",
        "tax_treatment": "exclusive",
        "subtotal": "10.00",
        "discount": "0.00",
        "tax": "2.50",
        "shipping": "0.00",
        "total": "12.50",
        "amount_paid": None,
        "balance_due": None,
        "line_items": [
            {
                "description": "Widget",
                "sku": None,
                "quantity": "1",
                "unit": None,
                "unit_price": "10.00",
                "discount": "0.00",
                "tax": "2.50",
                "amount": "12.50",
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
        document_number="INV-1",
        vendor={"name": "Example Vendor"},
        document_date="2026-12-10",
        currency="USD",
        subtotal=Decimal("10.00"),
        discount=Decimal("0.00"),
        tax=Decimal("2.50"),
        shipping=Decimal("0.00"),
        total=Decimal("12.50"),
        line_items=[
            InvoiceLineItemData(
                description="Widget",
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
                discount=Decimal("0.00"),
                tax=Decimal("2.50"),
                amount=Decimal("12.50"),
                source_page=1,
            )
        ],
        extraction={"provider": "mock", "model": "mock-model", "source_pages": [1], "confidence_level": None},
    )
    return InvoiceReadResult(
        raw_parsed=raw_parsed,
        invoice=invoice,
        page_sources=[{"page": 1, "text": "secret page text", "processing_method": "native_text"}],
        fingerprint=None,
    )


def _persisted(session: Session, owner: User | None = None) -> tuple[User, InvoiceRecord]:
    owner = owner or _user(session, f"{uuid.uuid4().hex}@example.com")
    document = _document(session, owner)
    batch = InvoicePersistenceService(session).create_batch(owner, document_ids=[document.id])
    record = InvoicePersistenceService(session).persist_extraction(
        owner, batch_id=batch.id, document_id=document.id, result=_result(document)
    )
    return owner, record


def _reviews(session: Session, invoice_id: str) -> list[InvoiceReview]:
    return list(session.scalars(select(InvoiceReview).where(InvoiceReview.invoice_id == invoice_id)))


def test_accept_pending_invoice_appends_one_history_row(session: Session) -> None:
    owner, record = _persisted(session)
    snapshot = dict(record.extraction_snapshot)
    service = InvoiceReviewService(session)

    approved = service.accept(owner, invoice_id=record.id, expected_version=1, note="ok")

    assert approved.review_status == "reviewed"
    assert approved.version == 2
    assert approved.total == Decimal("12.50")
    assert approved.extraction_snapshot == snapshot
    assert approved.extraction_snapshot["tax_treatment"] == "exclusive"
    reviews = _reviews(session, record.id)
    assert len(reviews) == 1
    assert reviews[0].action == "accept"
    assert reviews[0].version == 2
    assert reviews[0].user_id == owner.id
    assert reviews[0].reviewer_user_id == owner.id
    assert reviews[0].changes == {}
    assert reviews[0].note == "ok"
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 0
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12


def test_second_accept_does_not_append_another_row(session: Session) -> None:
    owner, record = _persisted(session)
    service = InvoiceReviewService(session)
    service.accept(owner, invoice_id=record.id, expected_version=1)
    again = service.accept(owner, invoice_id=record.id, expected_version=1)

    assert again.version == 2
    assert again.review_status == "reviewed"
    assert len(_reviews(session, record.id)) == 1


def test_accept_corrected_invoice_conflicts(session: Session) -> None:
    owner, record = _persisted(session)
    service = InvoiceReviewService(session)
    corrected = service.correct(owner, invoice_id=record.id, expected_version=1, changes={"notes": "fixed"})

    with pytest.raises(ConflictError):
        service.accept(owner, invoice_id=record.id, expected_version=corrected.version)

    session.refresh(corrected)
    assert corrected.review_status == "corrected"
    assert len(_reviews(session, record.id)) == 1


def test_correct_from_each_status_bumps_version_and_keeps_snapshot(session: Session) -> None:
    owner, pending = _persisted(session)
    service = InvoiceReviewService(session)
    snapshot = dict(pending.extraction_snapshot)

    from_pending = service.correct(owner, invoice_id=pending.id, expected_version=1, changes={"notes": "a"})
    assert from_pending.review_status == "corrected"
    assert from_pending.version == 2
    assert from_pending.notes == "a"
    assert from_pending.validation_status == "not_checked"
    assert from_pending.extraction_snapshot == snapshot

    _, reviewed = _persisted(session, owner)
    service.accept(owner, invoice_id=reviewed.id, expected_version=1)
    from_reviewed = service.correct(owner, invoice_id=reviewed.id, expected_version=2, changes={"notes": "b"})
    assert from_reviewed.review_status == "corrected"
    assert from_reviewed.version == 3

    from_corrected = service.correct(
        owner, invoice_id=from_reviewed.id, expected_version=3, changes={"total": "99.00"}
    )
    assert from_corrected.review_status == "corrected"
    assert from_corrected.version == 4
    assert from_corrected.validation_status == "invalid"
    assert any(item["code"] == "total_mismatch" for item in from_corrected.validation_errors)
    assert from_corrected.extraction_snapshot == dict(reviewed.extraction_snapshot)
    history = _reviews(session, from_reviewed.id)
    assert [item.action for item in history] == ["accept", "correct", "correct"]
    total_change = history[-1].changes["fields"]["total"]
    assert total_change == {"before": "12.50", "after": "99.00"}


def test_stale_correction_rolls_back(session: Session) -> None:
    owner, record = _persisted(session)
    service = InvoiceReviewService(session)

    with pytest.raises(ConflictError):
        service.correct(owner, invoice_id=record.id, expected_version=4, changes={"notes": "nope"})

    session.refresh(record)
    assert record.version == 1
    assert record.review_status == "pending"
    assert record.notes is None
    assert _reviews(session, record.id) == []


def test_other_user_and_admin_cannot_review(session: Session) -> None:
    owner, record = _persisted(session)
    stranger = _user(session, "stranger@example.com", role="admin")
    service = InvoiceReviewService(session)

    with pytest.raises(NotFoundError):
        service.accept(stranger, invoice_id=record.id, expected_version=1)
    with pytest.raises(NotFoundError):
        service.correct(stranger, invoice_id=record.id, expected_version=1, changes={"notes": "stolen"})
    with pytest.raises(ValidationError):
        service.correct(owner, invoice_id=record.id, expected_version=1, changes={"user_id": stranger.id})

    session.refresh(record)
    assert record.version == 1
    assert record.user_id == owner.id


def test_correction_replaces_lines_only_when_supplied(session: Session) -> None:
    owner, record = _persisted(session)
    service = InvoiceReviewService(session)
    service.correct(owner, invoice_id=record.id, expected_version=1, changes={"notes": "keep lines"})
    kept = list(session.scalars(select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id)))
    assert len(kept) == 1
    assert kept[0].description == "Widget"

    service.correct(
        owner,
        invoice_id=record.id,
        expected_version=2,
        changes={"line_items": [{"description": None, "quantity": "2", "source_page": 1}]},
    )
    replaced = list(session.scalars(select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id)))
    assert len(replaced) == 1
    assert replaced[0].description == ""
    assert replaced[0].quantity == Decimal("2")
    assert replaced[0].position == 0


def test_float_correction_writes_nothing(session: Session) -> None:
    owner, record = _persisted(session)
    with pytest.raises(ValidationError):
        InvoiceReviewService(session).correct(
            owner, invoice_id=record.id, expected_version=1, changes={"total": 99.0}
        )
    session.refresh(record)
    assert record.total == Decimal("12.50")
    assert _reviews(session, record.id) == []


def test_inclusive_tax_treatment_from_snapshot_is_used_for_revalidation(session: Session) -> None:
    owner, record = _persisted(session)
    snapshot = dict(record.extraction_snapshot)
    snapshot["tax_treatment"] = "inclusive"
    record.extraction_snapshot = snapshot
    session.commit()

    corrected = InvoiceReviewService(session).correct(
        owner, invoice_id=record.id, expected_version=1, changes={"notes": "recheck"}
    )

    assert corrected.validation_status == "invalid"
    assert corrected.extraction_snapshot["tax_treatment"] == "inclusive"
    assert corrected.extraction_snapshot["invoice"] == snapshot["invoice"]


def test_duplicate_warning_does_not_change_the_other_invoice(session: Session) -> None:
    owner, first = _persisted(session)
    _, second = _persisted(session, owner)
    InvoiceReviewService(session).correct(owner, invoice_id=second.id, expected_version=1, changes={"notes": "dup"})

    session.refresh(first)
    session.refresh(second)
    assert first.validation_warnings == []
    assert second.validation_status == "warning"
    assert any(item["code"] == "possible_duplicate" for item in second.validation_warnings)
