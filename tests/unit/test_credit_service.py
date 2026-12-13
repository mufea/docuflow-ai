from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from alembic.script import ScriptDirectory
from pydantic import ValidationError as ModelValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.domain import admin_grant_idempotency_key, month_grant_key
from docuflow.billing.ledger import CreditService
from docuflow.billing.plans import PricingPolicy
from docuflow.billing.wallet import CreditWalletService
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.exceptions import ConflictError, ValidationError
from docuflow.migrate import alembic_config
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Plan, User
from docuflow.security.passwords import hash_password
from docuflow.staging_checks import EXPECTED_ALEMBIC_HEAD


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
    session.add(User(email="ledger@example.com", password_hash=hash_password("super-secret-1"), name="Ledger"))
    session.commit()
    return session


def _user(session: Session) -> User:
    user = session.scalar(select(User))
    assert user is not None
    return user


def test_alembic_head_is_the_credit_service_revision() -> None:
    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_heads() == [EXPECTED_ALEMBIC_HEAD]
    assert EXPECTED_ALEMBIC_HEAD == "0007_credit_service_hardening"


def test_credit_integrity_migration_sql_is_frozen() -> None:
    source = Path("alembic/versions/0006_credit_integrity.py").read_text(encoding="utf-8")
    assert "docuflow.billing" not in source
    assert "entry_type IN ('grant', 'refund_reserve', 'release_reserve', 'reserve', 'settle')" in source


def test_negative_credit_setting_is_rejected() -> None:
    try:
        Settings(allow_negative_credits=True)
        raise AssertionError("expected startup rejection")
    except ModelValidationError:
        pass


def test_negative_credit_policy_is_rejected() -> None:
    session = _session()
    try:
        CreditService(session, policy=PricingPolicy(allow_negative=True))
        raise AssertionError("expected policy rejection")
    except ValidationError:
        pass


def test_admin_grant_key_stays_within_the_ledger_column() -> None:
    admin_id = "a" * 32
    user_id = "b" * 32
    reason = "x" * 200
    key = admin_grant_idempotency_key(admin_id=admin_id, user_id=user_id, reason=reason, amount=25)
    assert len(key) <= 120
    assert key.startswith(f"admin-grant:{user_id}:")
    assert key == admin_grant_idempotency_key(admin_id=admin_id, user_id=user_id, reason=reason, amount=25)


def test_opening_allowance_uses_the_month_key_once() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.ensure_account(user)
    key = month_grant_key(user.id, datetime.now(UTC))
    grants = list(session.scalars(select(CreditLedger).where(CreditLedger.idempotency_key == key)))
    assert len(grants) == 1
    assert grants[0].amount == 20
    assert service.ensure_account(user).balance == 20


def test_zero_wallet_receives_the_opening_allowance_once() -> None:
    session = _session()
    user = _user(session)
    wallet = CreditWalletService(session).create_wallet(user)
    assert wallet.balance == 0
    service = CreditService(session)
    funded = service.ensure_account(user)
    assert funded.balance == 20
    assert service.ensure_account(user).balance == 20
    key = month_grant_key(user.id, datetime.now(UTC))
    count = session.scalar(select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == key))
    assert count == 1


def test_legacy_month_grant_is_not_repeated() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=20,
            reserved=0,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.add(
        CreditLedger(
            user_id=user.id,
            amount=20,
            entry_type="grant",
            description="Monthly allowance for free",
            idempotency_key=f"grant:{user.id}:{now.date().isoformat()}",
        )
    )
    session.commit()
    service = CreditService(session)
    assert service.ensure_account(user).balance == 20
    assert service.ensure_account(user).balance == 20
    canonical = month_grant_key(user.id, now)
    assert session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == canonical)) is None


def test_refund_releases_only_the_job_that_owns_the_hold() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 8, job_id="job-a")
    service.reserve(user, 3, job_id="job-b")
    result = service.refund_reservation(user, 100, job_id="job-b")
    account = service.ensure_account(user)
    assert result.released == 3
    assert result.missing_reservation is False
    assert account.reserved == 8
    assert account.balance == 20
    held = session.get(CreditReservation, "job-a")
    released = session.get(CreditReservation, "job-b")
    assert held is not None and held.status == "active" and held.amount == 8
    assert released is not None and released.status == "refunded"


def test_settle_does_not_consume_another_jobs_reservation() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 8, job_id="job-a")
    service.reserve(user, 3, job_id="job-b")
    try:
        service.settle(user, 8, job_id="job-b")
        raise AssertionError("expected reservation mismatch")
    except ConflictError:
        pass
    account = service.ensure_account(user)
    assert account.reserved == 11
    assert account.balance == 20
    service.settle(user, 3, job_id="job-b")
    account = service.ensure_account(user)
    assert account.reserved == 8
    assert account.balance == 17
    held = session.get(CreditReservation, "job-a")
    settled = session.get(CreditReservation, "job-b")
    assert held is not None and held.status == "active"
    assert settled is not None and settled.status == "settled" and settled.settled_amount == 3


def test_repeat_reserve_with_a_different_amount_is_rejected() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 3, job_id="same")
    try:
        service.reserve(user, 4, job_id="same")
        raise AssertionError("expected duplicate reservation")
    except ConflictError:
        pass
    assert service.ensure_account(user).reserved == 3


def test_repeat_grant_with_a_different_amount_is_rejected() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.grant(user, 10, reason="bonus", idempotency_key="bonus-1")
    try:
        service.grant(user, 4, reason="bonus", idempotency_key="bonus-1")
        raise AssertionError("expected duplicate grant")
    except ConflictError:
        pass
    assert service.ensure_account(user).balance == 30
    grants = list(session.scalars(select(CreditLedger).where(CreditLedger.idempotency_key == "bonus-1")))
    assert len(grants) == 1
    assert grants[0].amount == 10
