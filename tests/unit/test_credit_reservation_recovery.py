from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.reconcile import CreditReconciliation
from docuflow.billing.recovery import CreditReservationRecovery, RecoveryDecision
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.jobs.clock import utc_now
from docuflow.jobs.retention import run_runtime_cleanup
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, Plan, User
from docuflow.security.passwords import hash_password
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


def _hold(session: Session, user: User, job_id: str, *, status: str, amount: int = 5) -> Job:
    job = Job(
        id=job_id,
        user_id=user.id,
        operation="merge",
        status=status,
        credits_reserved=amount,
        credits_settled=0,
    )
    session.add(job)
    session.commit()
    CreditService(session).reserve(user, amount, job_id=job_id)
    session.commit()
    return job


def _recovery(session: Session, *, minutes: int = 90) -> CreditReservationRecovery:
    return CreditReservationRecovery(session, heartbeat_fresh_after=utc_now() - timedelta(minutes=minutes))


def _account(session: Session, user: User) -> CreditAccount:
    account = session.get(CreditAccount, user.id)
    assert account is not None
    return account


def _ledger_count(session: Session, key: str) -> int:
    count = session.scalar(select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == key))
    return int(count or 0)


def test_completed_hold_is_settled_once_and_still_reconciles() -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-done", status="completed")
    recovery = _recovery(session)
    preview = recovery.assess("job-done")
    assert preview.decision is RecoveryDecision.SAFE_TO_SETTLE
    assert preview.applied is False
    assert _account(session, user).balance == 20
    first = recovery.apply("job-done", commit=True)
    second = recovery.apply("job-done", commit=True)
    account = _account(session, user)
    assert first.applied is True
    assert first.reason == "job_completed_hold_open"
    assert second.decision is RecoveryDecision.ALREADY_SETTLED
    assert second.applied is False
    assert account.balance == 15
    assert account.reserved == 0
    assert _ledger_count(session, "settle:job-done") == 1
    stored = session.get(Job, "job-done")
    assert stored is not None
    assert stored.credits_settled == 5
    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent


def test_interrupted_settlement_rolls_back_and_a_retry_settles_once() -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-crash", status="completed")
    started = recovery_apply_without_commit(session)
    assert started.applied is True
    session.rollback()
    account = _account(session, user)
    assert account.balance == 20
    assert account.reserved == 5
    assert session.get(CreditReservation, "job-crash") is not None
    assert session.get(CreditReservation, "job-crash").status == "active"
    finished = _recovery(session).apply("job-crash", commit=True)
    assert finished.applied is True
    assert _account(session, user).balance == 15
    assert _ledger_count(session, "settle:job-crash") == 1


def recovery_apply_without_commit(session: Session):
    return _recovery(session).apply("job-crash", commit=False)


def test_failed_and_cancelled_holds_are_released_once() -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-fail", status="failed")
    _hold(session, user, "job-stop", status="cancelled")
    recovery = _recovery(session)
    failed = recovery.apply("job-fail", commit=True)
    cancelled = recovery.apply("job-stop", commit=True)
    again = recovery.apply("job-fail", commit=True)
    account = _account(session, user)
    assert failed.decision is RecoveryDecision.SAFE_TO_RELEASE
    assert failed.reason == "job_failed_hold_open"
    assert cancelled.reason == "job_cancelled_hold_open"
    assert again.decision is RecoveryDecision.ALREADY_RELEASED
    assert account.balance == 20
    assert account.reserved == 0
    assert _ledger_count(session, "refund:job-fail") == 1
    assert _ledger_count(session, "settle:job-fail") == 0
    assert _ledger_count(session, "refund:job-stop") == 1


def test_age_does_not_release_a_running_or_queued_hold() -> None:
    session = _session()
    user = _user(session)
    running = _hold(session, user, "job-live", status="processing")
    queued = _hold(session, user, "job-wait", status="queued")
    old = utc_now() - timedelta(days=30)
    running.heartbeat_at = utc_now()
    running.created_at = old
    queued.created_at = old
    for job_id in ("job-live", "job-wait"):
        reservation = session.get(CreditReservation, job_id)
        assert reservation is not None
        reservation.created_at = old
    session.commit()
    recovery = _recovery(session)
    live = recovery.apply("job-live", commit=True)
    waiting = recovery.apply("job-wait", commit=True)
    assert live.decision is RecoveryDecision.NO_ACTION_RUNNING
    assert live.reason == "processing_heartbeat_fresh"
    assert waiting.decision is RecoveryDecision.REQUIRES_RETRY
    assert waiting.reason == "job_queued"
    assert _account(session, user).reserved == 10
    assert _ledger_count(session, "refund:job-live") == 0
    assert _ledger_count(session, "settle:job-live") == 0


def test_stale_processing_hold_is_not_released_by_recovery() -> None:
    session = _session()
    user = _user(session)
    job = _hold(session, user, "job-stale", status="processing")
    job.heartbeat_at = utc_now() - timedelta(hours=5)
    job.started_at = job.heartbeat_at
    session.commit()
    result = _recovery(session).apply("job-stale", commit=True)
    assert result.decision is RecoveryDecision.REQUIRES_RETRY
    assert result.reason == "processing_heartbeat_stale"
    assert result.applied is False
    assert _account(session, user).reserved == 5
    reservation = session.get(CreditReservation, "job-stale")
    assert reservation is not None
    assert reservation.status == "active"


def test_unknown_job_state_and_missing_job_stay_unchanged() -> None:
    session = _session()
    user = _user(session)
    unknown = _hold(session, user, "job-odd", status="processing")
    unknown.status = "paused"
    session.commit()
    CreditService(session).reserve(user, 4, job_id="job-gone")
    session.commit()
    recovery = _recovery(session)
    odd = recovery.apply("job-odd", commit=True)
    missing = recovery.apply("job-gone", commit=True)
    assert odd.decision is RecoveryDecision.REQUIRES_MANUAL_REVIEW
    assert odd.reason == "job_status_unknown"
    assert missing.decision is RecoveryDecision.REQUIRES_MANUAL_REVIEW
    assert missing.reason == "job_missing"
    assert _account(session, user).reserved == 9
    assert session.get(CreditReservation, "job-gone").status == "active"


def test_conflicting_ledger_and_owner_mismatch_are_blocked() -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-both", status="completed")
    session.add(
        CreditLedger(
            user_id=user.id,
            amount=-5,
            entry_type="settle",
            description="Settled job charge",
            idempotency_key="settle:job-both",
            job_id="job-both",
        )
    )
    session.add(
        CreditLedger(
            user_id=user.id,
            amount=0,
            entry_type="refund_reserve",
            description="Refund reservation for failed or cancelled job",
            idempotency_key="refund:job-both",
            job_id="job-both",
        )
    )
    other = User(email="other@example.com", password_hash=hash_password("super-secret-1"), name="Other")
    session.add(other)
    session.commit()
    mismatched = Job(
        id="job-cross",
        user_id=other.id,
        operation="merge",
        status="completed",
        credits_reserved=3,
        credits_settled=0,
    )
    session.add(mismatched)
    CreditService(session).ensure_account(user)
    session.add(
        CreditReservation(
            job_id="job-cross",
            user_id=user.id,
            amount=3,
            status="active",
            settled_amount=0,
        )
    )
    session.commit()
    recovery = _recovery(session)
    conflict = recovery.apply("job-both", commit=True)
    crossed = recovery.apply("job-cross", commit=True)
    assert conflict.decision is RecoveryDecision.RECOVERY_BLOCKED
    assert conflict.reason == "settle_and_refund_present"
    assert crossed.decision is RecoveryDecision.RECOVERY_BLOCKED
    assert crossed.reason == "owner_mismatch"
    assert session.get(CreditReservation, "job-both").status == "active"
    assert session.get(CreditReservation, "job-cross").status == "active"
    assert _account(session, user).balance == 20


def test_settled_hold_is_not_released_and_released_hold_is_not_settled() -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-paid", status="completed")
    _hold(session, user, "job-back", status="failed")
    recovery = _recovery(session)
    recovery.apply("job-paid", commit=True)
    recovery.apply("job-back", commit=True)
    paid = session.get(Job, "job-paid")
    assert paid is not None
    paid.status = "failed"
    session.commit()
    blocked_release = recovery.apply("job-paid", commit=True)
    blocked_settle = recovery.apply("job-back", commit=True)
    assert blocked_release.decision is RecoveryDecision.RECOVERY_BLOCKED
    assert blocked_settle.decision is RecoveryDecision.ALREADY_RELEASED
    assert _ledger_count(session, "settle:job-paid") == 1
    assert _ledger_count(session, "refund:job-paid") == 0
    assert _ledger_count(session, "refund:job-back") == 1
    assert _ledger_count(session, "settle:job-back") == 0


def test_cleanup_settles_a_completed_hold_and_leaves_a_live_job(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    _hold(session, user, "job-cleanup", status="completed")
    live = _hold(session, user, "job-live", status="processing")
    live.heartbeat_at = utc_now()
    live.created_at = utc_now() - timedelta(days=10)
    reservation = session.get(CreditReservation, "job-live")
    assert reservation is not None
    reservation.created_at = live.created_at
    session.commit()
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url="sqlite+pysqlite:///:memory:",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
        job_stale_minutes=90,
        cleanup_interval_seconds=0,
    )
    stats = run_runtime_cleanup(session, FilesystemStorage(tmp_path / "storage"), settings)
    assert stats.settled_recoveries == 1
    assert stats.abandoned_jobs == 0
    assert _account(session, user).balance == 15
    assert _account(session, user).reserved == 5
    assert session.get(CreditReservation, "job-cleanup").status == "settled"
    assert session.get(CreditReservation, "job-live").status == "active"
