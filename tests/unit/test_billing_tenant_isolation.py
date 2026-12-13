from __future__ import annotations

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.reconcile import CreditReconciliation
from docuflow.billing.recovery import CreditReservationRecovery, RecoveryDecision
from docuflow.db import Base
from docuflow.exceptions import ConflictError
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, Plan, User
from docuflow.security.passwords import hash_password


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


def _user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def _account(session: Session, user: User) -> CreditAccount:
    account = session.get(CreditAccount, user.id)
    assert account is not None
    return account


def test_cross_tenant_reserve_settle_and_release_are_rejected() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    other = _user(session, "other@example.com")
    job = Job(id="job-owner", user_id=owner.id, operation="merge", status="completed", credits_reserved=5)
    session.add(job)
    session.commit()
    owner_credits = CreditService(session)
    other_credits = CreditService(session)
    owner_credits.ensure_account(owner)
    other_credits.ensure_account(other)
    owner_credits.reserve(owner, 5, job_id=job.id)
    session.commit()
    owner_balance = _account(session, owner).balance
    other_balance = _account(session, other).balance
    other_reserved = _account(session, other).reserved

    for action in (
        lambda: other_credits.reserve(other, 5, job_id=job.id),
        lambda: other_credits.settle(other, 5, job_id=job.id),
        lambda: other_credits.refund_reservation(other, 5, job_id=job.id),
    ):
        try:
            action()
            raise AssertionError("expected another account's job to be rejected")
        except ConflictError:
            session.rollback()

    assert _account(session, owner).balance == owner_balance
    assert _account(session, owner).reserved == 5
    assert _account(session, other).balance == other_balance
    assert _account(session, other).reserved == other_reserved
    reservation = session.get(CreditReservation, job.id)
    assert reservation is not None
    assert reservation.user_id == owner.id
    assert reservation.status == "active"
    settles = session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == f"settle:{job.id}")
    )
    assert settles == 0


def test_settle_without_a_hold_cannot_target_another_accounts_job() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    other = _user(session, "other@example.com")
    job = Job(id="job-open", user_id=owner.id, operation="merge", status="completed", credits_reserved=4)
    session.add(job)
    session.commit()
    other_credits = CreditService(session)
    other_credits.ensure_account(other)
    session.commit()
    before = _account(session, other).balance
    try:
        other_credits.settle(other, 4, job_id=job.id)
        raise AssertionError("expected settlement of another account's job to be rejected")
    except ConflictError:
        session.rollback()
    assert _account(session, other).balance == before
    assert session.get(CreditReservation, job.id) is None
    assert (
        session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-open")
        )
        == 0
    )


def test_owner_can_still_settle_and_reconcile_only_their_wallet() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    other = _user(session, "other@example.com")
    job = Job(id="job-own", user_id=owner.id, operation="merge", status="completed", credits_reserved=5)
    session.add(job)
    session.commit()
    credits = CreditService(session)
    credits.ensure_account(owner)
    credits.ensure_account(other)
    credits.reserve(owner, 5, job_id=job.id)
    credits.settle(owner, 5, job_id=job.id)
    session.commit()
    owner_report = CreditReconciliation(session).reconcile(owner)
    other_report = CreditReconciliation(session).reconcile(other)
    assert owner_report.consistent
    assert owner_report.user_id == owner.id
    assert owner_report.balance == 15
    assert other_report.user_id == other.id
    assert other_report.balance == 20
    assert other_report.entry_count == 1
    assert owner_report.entry_count > other_report.entry_count


def test_recovery_for_another_account_does_not_settle_or_reveal_the_hold() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    other = _user(session, "other@example.com")
    job = Job(id="job-recover", user_id=owner.id, operation="merge", status="completed", credits_reserved=5)
    session.add(job)
    session.commit()
    credits = CreditService(session)
    credits.ensure_account(owner)
    credits.ensure_account(other)
    credits.reserve(owner, 5, job_id=job.id)
    session.commit()
    recovery = CreditReservationRecovery(session)
    refused = recovery.apply(job.id, commit=True, owner=other)
    scoped = recovery.recover_active(commit=True, owner=other)
    assert refused.decision is RecoveryDecision.RECOVERY_BLOCKED
    assert refused.reason == "caller_mismatch"
    assert refused.applied is False
    assert refused.reservation_status is None
    assert refused.job_status is None
    assert refused.user_id == other.id
    assert scoped == ()
    assert _account(session, owner).reserved == 5
    assert session.get(CreditReservation, job.id).status == "active"
    allowed = recovery.apply(job.id, commit=True, owner=owner)
    assert allowed.applied is True
    assert _account(session, owner).balance == 15
    assert (
        session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-recover")
        )
        == 1
    )
