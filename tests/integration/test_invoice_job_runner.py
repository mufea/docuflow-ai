from __future__ import annotations

import threading
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.config import Settings
from docuflow.invoices.financial import duplicate_fingerprint
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import InvoiceData
from docuflow.jobs.runner import JobRunner
from docuflow.models import InvoiceRecord, Job, User
from docuflow.services.documents import DocumentService
from docuflow.storage.filesystem import FilesystemStorage
from tests.pdf.conftest import write_text_pdf

pytestmark = pytest.mark.integration


def _result(document_id: str, user_id: str) -> InvoiceReadResult:
    invoice = InvoiceData(
        document_id=document_id,
        document_type="invoice",
        source_type="digital_pdf",
        document_number="INV-9",
        vendor={"name": "Acme"},
        document_date=date(2026, 12, 10),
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
        "document_date": "2026-12-10",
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
    return InvoiceReadResult(
        raw_parsed=raw_parsed,
        invoice=invoice,
        page_sources=[{"page": 1, "text": "secret page text", "processing_method": "native_text"}],
        fingerprint=duplicate_fingerprint(
            user_id=user_id,
            vendor_name="Acme",
            document_number="INV-9",
            document_date=date(2026, 12, 10),
            currency="USD",
            total=Decimal("10.00"),
        ),
    )


def test_concurrent_invoice_jobs_persist_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = pg_session.scalar(select(User).where(User.email == "pg@example.com"))
    assert owner is not None
    CreditService(pg_session).ensure_account(owner)
    pg_session.commit()
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url="sqlite+pysqlite:///:memory:",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
    )
    storage = FilesystemStorage(tmp_path / "storage")
    path = write_text_pdf(tmp_path / "invoice.pdf", ["invoice body text for postgres"])
    document = DocumentService(pg_session, storage, settings).store_upload(owner, path, "invoice.pdf")
    job = Job(
        user_id=owner.id,
        operation="read_invoice",
        status="queued",
        credits_reserved=3,
        input_document_ids=[document.id],
        params={},
    )
    pg_session.add(job)
    pg_session.commit()
    CreditService(pg_session).reserve(owner, 3, job_id=job.id)
    pg_session.commit()

    def fake_read(_path: Path, *, document_id: str, user_id: str, **_kwargs: object) -> InvoiceReadResult:
        return _result(document_id, user_id)

    monkeypatch.setattr("docuflow.jobs.runner.read_invoice", fake_read)
    runner = JobRunner(session_factory=pg_session_factory, storage=storage, settings=settings, ai=object())

    threads = [
        threading.Thread(target=runner.process, args=(job.id,)),
        threading.Thread(target=runner.process, args=(job.id,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    pg_session.expire_all()
    stored = pg_session.get(Job, job.id)
    records = list(pg_session.scalars(select(InvoiceRecord).where(InvoiceRecord.user_id == owner.id)))
    assert stored is not None
    assert stored.status == "completed"
    assert len(records) == 1
    assert stored.result_payload == {"invoice_ids": [records[0].id]}
    assert records[0].extraction_snapshot["invoice"]["document_number"] == "INV-9"
    assert all("text" not in item for item in records[0].extraction_snapshot["page_sources"])
    assert records[0].extraction_snapshot["tax_treatment"] == "exclusive"
    assert pg_session.scalar(select(func.count()).select_from(InvoiceRecord)) == 1
