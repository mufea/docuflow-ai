from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.recovery import CreditReservationRecovery, RecoveryDecision
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.exceptions import AuthorizationError, ConflictError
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
    session.add(User(email="other@example.com", password_hash=hash_password("super-secret-1"), name="Other"))
    session.commit()
    return session


def _user(session: Session, email: str = "owner@example.com") -> User:
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def _service(session: Session, tmp_path: Path) -> JobService:
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url="sqlite+pysqlite:///:memory:",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
    )
    return JobService(session, DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings), settings)


def _job(session: Session, user: User, job_id: str, *, status: str = "completed") -> Job:
    job = Job(
        id=job_id,
        user_id=user.id,
        operation="merge",
        status=status,
        credits_reserved=5,
        credits_settled=0,
    )
    session.add(job)
    session.commit()
    return job


def test_active_reservation_blocks_job_deletion_and_keeps_the_hold(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    job = _job(session, user, "job-open", status="cancelled")
    CreditService(session).reserve(user, 5, job_id=job.id)
    session.commit()
    balance = session.get(CreditAccount, user.id)
    assert balance is not None
    reserved_before = balance.reserved

    try:
        _service(session, tmp_path).remove(user, job.id)
        raise AssertionError("expected credit history to keep the job")
    except ConflictError:
        session.rollback()

    assert session.get(Job, job.id) is not None
    reservation = session.get(CreditReservation, job.id)
    assert reservation is not None
    assert reservation.user_id == user.id
    assert reservation.status == "active"
    assert session.get(CreditAccount, user.id).reserved == reserved_before
    assert session.scalar(select(func.count()).select_from(CreditLedger).where(CreditLedger.job_id == job.id)) == 1


def test_settled_job_and_its_ledger_cannot_be_removed(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    job = _job(session, user, "job-paid")
    credits = CreditService(session)
    credits.reserve(user, 5, job_id=job.id)
    credits.settle(user, 5, job_id=job.id)
    job.credits_settled = 5
    session.commit()

    try:
        _service(session, tmp_path).remove(user, job.id)
        raise AssertionError("expected a settled job to stay")
    except ConflictError:
        session.rollback()

    assert session.get(Job, job.id) is not None
    reservation = session.get(CreditReservation, job.id)
    assert reservation is not None
    assert reservation.status == "settled"
    assert (
        session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-paid")
        )
        == 1
    )


def test_ledger_for_a_missing_job_stays_auditable_and_recovery_does_not_release_it() -> None:
    session = _session()
    user = _user(session)
    CreditService(session).ensure_account(user)
    session.add(
        CreditLedger(
            user_id=user.id,
            amount=-4,
            entry_type="settle",
            description="Settled job charge",
            idempotency_key="settle:job-gone",
            job_id="job-gone",
        )
    )
    session.commit()
    balance = session.get(CreditAccount, user.id).balance
    result = CreditReservationRecovery(session).apply("job-gone", commit=True)
    again = CreditReservationRecovery(session).apply("job-gone", commit=True)
    assert result.decision is RecoveryDecision.REQUIRES_MANUAL_REVIEW
    assert result.reason == "job_missing"
    assert result.applied is False
    assert again.decision is result.decision
    assert again.applied is False
    assert session.get(CreditAccount, user.id).balance == balance
    assert session.get(Job, "job-gone") is None
    assert (
        session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-gone")
        )
        == 1
    )


def test_another_account_cannot_remove_a_job_that_has_credit_history(tmp_path: Path) -> None:
    session = _session()
    owner = _user(session)
    other = _user(session, "other@example.com")
    job = _job(session, owner, "job-owned", status="failed")
    CreditService(session).reserve(owner, 5, job_id=job.id)
    session.commit()

    try:
        _service(session, tmp_path).remove(other, job.id)
        raise AssertionError("expected another account to be refused")
    except AuthorizationError:
        session.rollback()

    assert session.get(Job, job.id) is not None
    assert session.get(CreditReservation, job.id).user_id == owner.id


def test_refused_delete_leaves_result_documents_in_place(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    job = _job(session, user, "job-files", status="failed")
    document = Document(
        user_id=user.id,
        original_filename="result.pdf",
        content_type="application/pdf",
        kind="pdf",
        byte_size=4,
        storage_key="results/result.pdf",
        sha256="c" * 64,
        origin="job:merge",
        expires_at=job.created_at,
    )
    session.add(document)
    session.flush()
    job.result_document_ids = [document.id]
    CreditService(session).reserve(user, 5, job_id=job.id)
    session.commit()

    try:
        _service(session, tmp_path).remove(user, job.id)
        raise AssertionError("expected the financial guard to run before document deletion")
    except ConflictError:
        session.rollback()

    assert session.get(Document, document.id) is not None
    assert session.get(Job, job.id).result_document_ids == [document.id]


def test_job_delete_without_credit_history_rolls_back_when_commit_fails(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    job = Job(id="job-plain", user_id=user.id, operation="merge", status="completed", credits_reserved=0)
    session.add(job)
    session.commit()
    service = _service(session, tmp_path)

    def fail_commit() -> None:
        session.flush()
        raise RuntimeError("commit failed")

    service.session.commit = fail_commit  # type: ignore[method-assign]
    try:
        service.remove(user, job.id)
        raise AssertionError("expected the commit failure to surface")
    except RuntimeError:
        session.rollback()

    assert session.get(Job, job.id) is not None
    assert session.scalar(select(func.count()).select_from(CreditLedger).where(CreditLedger.job_id == job.id)) == 0
