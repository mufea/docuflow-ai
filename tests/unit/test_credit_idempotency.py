from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.reconcile import CreditReconciliation
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.exceptions import ConflictError
from docuflow.jobs.refunds import fail_job_and_refund
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Document, Job, Plan, User
from docuflow.security.passwords import hash_password
from docuflow.services.documents import DocumentService
from docuflow.services.jobs import JobService
from docuflow.storage.filesystem import FilesystemStorage


def _session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)()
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
    session.add(User(email="owner@example.com", password_hash=hash_password("super-secret-1"), name="Owner"))
    session.commit()
    return session


def _user(session: Session) -> User:
    user = session.scalar(select(User))
    assert user is not None
    return user


def _document(session: Session, user: User, name: str = "a.pdf") -> Document:
    document = Document(
        user_id=user.id,
        original_filename=name,
        content_type="application/pdf",
        kind="pdf",
        byte_size=100,
        page_count=1,
        storage_key=f"objects/{name}",
        sha256="a" * 64,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(document)
    session.commit()
    return document


def _jobs(session: Session, tmp_path: Path) -> JobService:
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url="sqlite+pysqlite:///:memory:",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
    )
    documents = DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings)
    return JobService(session, documents, settings)


def _account(session: Session, user: User) -> CreditAccount:
    account = session.get(CreditAccount, user.id)
    assert account is not None
    return account


def test_uncommitted_reserve_settle_and_refund_roll_back() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    session.commit()

    service.reserve(user, 5, job_id="job-roll")
    session.rollback()
    account = _account(session, user)
    assert account.balance == 20
    assert account.reserved == 0
    assert session.get(CreditReservation, "job-roll") is None
    assert session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == "reserve:job-roll")) is None

    service.reserve(user, 5, job_id="job-roll")
    session.commit()
    service.settle(user, 5, job_id="job-roll")
    session.rollback()
    account = _account(session, user)
    assert account.balance == 20
    assert account.reserved == 5
    reservation = session.get(CreditReservation, "job-roll")
    assert reservation is not None
    assert reservation.status == "active"
    assert session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-roll")) is None

    job = Job(id="job-roll", user_id=user.id, operation="merge", status="processing", credits_reserved=5)
    session.add(job)
    session.commit()
    result = fail_job_and_refund(session, job.id, code="timeout", message="roll back", commit=False)
    assert result.claimed is True
    assert result.refund is not None
    assert result.refund.released == 5
    session.rollback()
    account = _account(session, user)
    assert account.reserved == 5
    assert account.balance == 20
    restored = session.get(CreditReservation, "job-roll")
    assert restored is not None
    assert restored.status == "active"
    stored_job = session.get(Job, "job-roll")
    assert stored_job is not None
    assert stored_job.status == "processing"
    assert session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == "refund:job-roll")) is None


def test_settle_with_a_different_amount_is_rejected() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 5, job_id="job-amount")
    service.settle(user, 5, job_id="job-amount")
    session.commit()
    try:
        service.settle(user, 4, job_id="job-amount")
        raise AssertionError("expected conflicting settlement")
    except ConflictError:
        session.rollback()
    account = _account(session, user)
    assert account.balance == 15
    assert account.reserved == 0
    settles = session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-amount")
    )
    assert settles == 1


def test_settled_job_still_reconciles() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 5, job_id="job-ok")
    service.settle(user, 5, job_id="job-ok")
    session.commit()
    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.balance == 15
    assert report.reserved == 0


def test_job_replay_does_not_reserve_twice_and_conflict_is_rejected(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    document = _document(session, user)
    CreditService(session).ensure_account(user)
    session.commit()
    service = _jobs(session, tmp_path)
    created = service.create(
        user,
        operation="merge",
        document_ids=[document.id],
        params={"order": "keep"},
        idempotency_key="job-key",
    )
    replay = service.create(
        user,
        operation="merge",
        document_ids=[document.id],
        params={"order": "keep"},
        idempotency_key="job-key",
    )
    assert replay.id == created.id
    account = _account(session, user)
    assert account.reserved == 1
    assert account.balance == 20
    reserves = session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == f"reserve:{created.id}")
    )
    assert reserves == 1
    try:
        service.create(
            user,
            operation="split",
            document_ids=[document.id],
            params={"order": "keep"},
            idempotency_key="job-key",
        )
        raise AssertionError("expected conflicting job request")
    except ConflictError:
        pass
    assert _account(session, user).reserved == 1
