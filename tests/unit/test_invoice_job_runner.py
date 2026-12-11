from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker
from tests.pdf.conftest import write_text_pdf

from docuflow.billing.ledger import CreditService
from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.exceptions import ValidationError
from docuflow.invoices.financial import duplicate_fingerprint
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData, InvoiceLineItemData
from docuflow.jobs.runner import JobRunner
from docuflow.models import (
    CreditLedger,
    Document,
    InvoiceBatch,
    InvoiceLineItem,
    InvoiceRecord,
    InvoiceReview,
    Job,
    Plan,
    User,
)
from docuflow.security.passwords import hash_password
from docuflow.services.documents import DocumentService
from docuflow.services.jobs import JobService
from docuflow.storage.filesystem import FilesystemStorage


def _factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'jobs.db'}", future=True)

    @event.listens_for(engine, "connect")
    def _foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    session = factory()
    session.add(
        Plan(
            slug="free",
            name="Free",
            monthly_credits=20,
            max_file_bytes=1_000_000,
            max_pages=10,
            max_ai_requests_per_day=2,
            features={},
        )
    )
    session.commit()
    session.close()
    return factory


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url=f"sqlite+pysqlite:///{tmp_path / 'unused.db'}",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
    )


def _user(session: Session, email: str) -> User:
    user = User(email=email, password_hash=hash_password("super-secret-1"), name="Owner")
    session.add(user)
    session.commit()
    CreditService(session).ensure_account(user)
    session.commit()
    return user


def _upload(session: Session, user: User, tmp_path: Path, name: str) -> Document:
    storage = FilesystemStorage(tmp_path / "storage")
    path = write_text_pdf(tmp_path / name, ["invoice body text for the runner"])
    return DocumentService(session, storage, _settings(tmp_path)).store_upload(user, path, name)


def _job(session: Session, user: User, document_ids: list[str], *, operation: str = "read_invoice") -> Job:
    job = Job(
        user_id=user.id,
        operation=operation,
        status="queued",
        credits_reserved=3,
        input_document_ids=document_ids,
        params={},
    )
    session.add(job)
    session.commit()
    CreditService(session).reserve(user, 3, job_id=job.id)
    session.commit()
    return job


def _runner(tmp_path: Path, factory: sessionmaker[Session]) -> JobRunner:
    return JobRunner(
        session_factory=factory,
        storage=FilesystemStorage(tmp_path / "storage"),
        settings=_settings(tmp_path),
        ai=object(),
    )


def _result(document_id: str, user_id: str, *, document_number: str = "INV-1") -> InvoiceReadResult:
    raw_parsed = {
        "document_type": "invoice",
        "document_number": document_number,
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
        document_id=document_id,
        document_type="invoice",
        source_type="digital_pdf",
        document_number=document_number,
        vendor={"name": "Example Vendor"},
        document_date=date(2026, 12, 10),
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
        fingerprint=duplicate_fingerprint(
            user_id=user_id,
            vendor_name="Example Vendor",
            document_number=document_number,
            document_date=date(2026, 12, 10),
            currency="USD",
            total=Decimal("12.50"),
        ),
    )


def _install_reader(monkeypatch: pytest.MonkeyPatch, numbers: dict[str, str]) -> list[str]:
    calls: list[str] = []

    def fake_read(_path: Path, *, document_id: str, user_id: str, **_kwargs: object) -> InvoiceReadResult:
        calls.append(document_id)
        return _result(document_id, user_id, document_number=numbers.get(document_id, "INV-1"))

    monkeypatch.setattr("docuflow.jobs.runner.read_invoice", fake_read)
    return calls


def test_read_invoice_job_persists_every_document_in_one_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    first = _upload(session, owner, tmp_path, "a.pdf")
    second = _upload(session, owner, tmp_path, "b.pdf")
    job = _job(session, owner, [first.id, second.id])
    calls = _install_reader(monkeypatch, {first.id: "INV-1", second.id: "INV-2"})

    _runner(tmp_path, factory).process(job.id)
    session.expire_all()

    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "completed"
    assert list(stored.result_payload) == ["invoice_ids"]
    assert "secret page text" not in str(stored.result_payload)
    records = list(session.scalars(select(InvoiceRecord).where(InvoiceRecord.user_id == owner.id)))
    by_id = {record.id: record for record in records}
    ordered = [by_id[item] for item in stored.result_payload["invoice_ids"]]
    assert [record.document_id for record in ordered] == [first.id, second.id]
    assert all(record.review_status == "pending" and record.version == 1 for record in ordered)
    assert session.scalar(select(func.count()).select_from(InvoiceReview)) == 0
    assert session.scalar(select(func.count()).select_from(InvoiceBatch)) == 1
    batch = session.scalars(select(InvoiceBatch)).one()
    assert batch.idempotency_key == job.id
    assert session.scalar(select(func.count()).select_from(InvoiceLineItem)) == 2
    for record in ordered:
        assert record.extraction_snapshot["tax_treatment"] == "exclusive"
        assert all("text" not in item for item in record.extraction_snapshot["page_sources"])
    assert calls == [first.id, second.id]
    assert stored.credits_settled == 3
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12


def test_extraction_failure_refunds_and_leaves_no_invoice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    document = _upload(session, owner, tmp_path, "a.pdf")
    job = _job(session, owner, [document.id])

    def fail_read(*_args: object, **_kwargs: object) -> InvoiceReadResult:
        raise ValidationError("No usable document text was found; the AI provider was not called.")

    monkeypatch.setattr("docuflow.jobs.runner.read_invoice", fail_read)
    _runner(tmp_path, factory).process(job.id)
    session.expire_all()

    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "failed"
    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 0
    assert session.scalar(select(func.count()).select_from(InvoiceLineItem)) == 0
    assert session.scalar(select(func.count()).select_from(InvoiceBatch)) == 0
    assert session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == f"refund:{job.id}")) is not None


def test_persistence_failure_rolls_back_the_batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    document = _upload(session, owner, tmp_path, "a.pdf")
    job = _job(session, owner, [document.id])
    _install_reader(monkeypatch, {document.id: "INV-1"})

    def fail_persist(_self: object, _owner: User, **_kwargs: object) -> InvoiceRecord:
        raise RuntimeError("forced persistence failure")

    monkeypatch.setattr("docuflow.services.invoices.InvoicePersistenceService.persist_extraction", fail_persist)
    _runner(tmp_path, factory).process(job.id)

    check = factory()
    try:
        stored = check.get(Job, job.id)
        assert stored is not None
        assert stored.status == "failed"
        assert check.scalar(select(func.count()).select_from(InvoiceRecord)) == 0
        assert check.scalar(select(func.count()).select_from(InvoiceBatch)) == 0
        assert check.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == f"settle:{job.id}")) is None
        assert check.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == f"refund:{job.id}")) is not None
    finally:
        check.close()


def test_replaying_the_same_job_does_not_replace_the_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    document = _upload(session, owner, tmp_path, "a.pdf")
    job = _job(session, owner, [document.id])
    _install_reader(monkeypatch, {document.id: "INV-1"})
    runner = _runner(tmp_path, factory)
    runner.process(job.id)
    session.expire_all()
    original = session.scalars(select(InvoiceRecord)).one()
    snapshot = dict(original.extraction_snapshot)
    invoice_id = original.id

    stored = session.get(Job, job.id)
    assert stored is not None
    stored.status = "queued"
    session.commit()
    runner.process(job.id)
    session.expire_all()

    records = list(session.scalars(select(InvoiceRecord)))
    assert len(records) == 1
    assert records[0].id == invoice_id
    assert records[0].extraction_snapshot == snapshot
    assert session.scalars(select(InvoiceBatch)).one().processed_documents == 1


def test_a_later_job_can_invoice_the_same_document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    document = _upload(session, owner, tmp_path, "a.pdf")
    first_job = _job(session, owner, [document.id])
    _install_reader(monkeypatch, {document.id: "INV-1"})
    runner = _runner(tmp_path, factory)
    runner.process(first_job.id)
    session.expire_all()
    first = session.scalars(select(InvoiceRecord)).one()
    assert first.validation_warnings == []

    second_job = _job(session, owner, [document.id])
    runner.process(second_job.id)
    session.expire_all()
    records = list(session.scalars(select(InvoiceRecord).order_by(InvoiceRecord.created_at)))
    assert len(records) == 2
    assert records[0].id == first.id
    assert records[0].validation_warnings == []
    assert records[1].batch_id != records[0].batch_id
    assert any(item["code"] == "possible_duplicate" for item in records[1].validation_warnings)


def test_other_users_document_fails_without_an_invoice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    stranger = _user(session, "stranger@example.com")
    document = _upload(session, stranger, tmp_path, "a.pdf")
    job = _job(session, owner, [document.id])
    calls = _install_reader(monkeypatch, {document.id: "INV-1"})

    _runner(tmp_path, factory).process(job.id)
    session.expire_all()

    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "failed"
    assert calls == []
    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 0


def test_non_invoice_job_writes_no_invoice(tmp_path: Path) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    document = _upload(session, owner, tmp_path, "a.pdf")
    job = _job(session, owner, [document.id], operation="extract_text")
    runner = _runner(tmp_path, factory)

    def fake_op(
        _job: Job, _inputs: list[Path], _work: Path, _password: str | None
    ) -> tuple[list[Path], dict[str, str]]:
        return [], {"text": "hello"}

    runner._run_operation = fake_op  # type: ignore[method-assign]
    runner.process(job.id)
    session.expire_all()

    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "completed"
    assert stored.result_payload["text"] == "hello"
    assert stored.result_payload["result_files"] == []
    assert "invoice_ids" not in stored.result_payload
    assert session.scalar(select(func.count()).select_from(InvoiceRecord)) == 0


def test_public_job_create_rejects_read_invoice(tmp_path: Path) -> None:
    factory = _factory(tmp_path)
    session = factory()
    owner = _user(session, "owner@example.com")
    settings = _settings(tmp_path)
    documents = DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings)
    with pytest.raises(ValidationError, match="Unknown processing operation"):
        JobService(session, documents, settings).create(
            owner,
            operation="read_invoice",
            document_ids=["missing"],
            params={},
            idempotency_key=None,
        )
