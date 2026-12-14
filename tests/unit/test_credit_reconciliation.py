from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.domain import LedgerEntryDraft, LedgerEntryType
from docuflow.billing.ledger import CreditService
from docuflow.billing.reconcile import CreditReconciliation, DiscrepancyKind
from docuflow.billing.wallet import CreditWalletService
from docuflow.config import Settings
from docuflow.db import Base
from docuflow.jobs.completion import complete_job_if_processing
from docuflow.jobs.refunds import fail_job_and_refund
from docuflow.migrate import alembic_config
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, Plan, User
from docuflow.security.passwords import hash_password
from docuflow.services.documents import DocumentService
from docuflow.services.jobs import JobService
from docuflow.staging_checks import EXPECTED_ALEMBIC_HEAD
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


def _user(session: Session, email: str = "owner@example.com") -> User:
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def _add_user(session: Session, email: str) -> User:
    user = User(email=email, password_hash=hash_password("super-secret-1"), name="Other")
    session.add(user)
    session.commit()
    return user


def _job(session: Session, user: User, job_id: str, *, status: str, credits: int) -> Job:
    job = Job(
        id=job_id,
        user_id=user.id,
        operation="merge",
        status=status,
        params={},
        input_document_ids=[],
        credits_reserved=credits,
    )
    session.add(job)
    session.commit()
    return job


def _ledger(
    session: Session,
    user: User,
    *,
    amount: int,
    entry_type: str,
    key: str,
    job_id: str | None = None,
) -> None:
    session.add(
        CreditLedger(
            user_id=user.id,
            amount=amount,
            entry_type=entry_type,
            description="",
            idempotency_key=key,
            job_id=job_id,
        )
    )
    session.commit()


def _reservation(
    session: Session,
    user: User,
    job_id: str,
    *,
    amount: int,
    status: str,
    settled_amount: int = 0,
) -> None:
    now = datetime.now(UTC)
    session.add(
        CreditReservation(
            job_id=job_id,
            user_id=user.id,
            amount=amount,
            status=status,
            settled_amount=settled_amount,
            created_at=now,
            updated_at=now,
        )
    )
    session.commit()


def _snapshot(session: Session) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]], list[tuple[object, ...]]]:
    accounts = [
        (row.user_id, row.balance, row.reserved, row.version)
        for row in session.scalars(select(CreditAccount).order_by(CreditAccount.user_id))
    ]
    ledger = [
        (row.id, row.user_id, row.amount, row.entry_type, row.idempotency_key, row.job_id)
        for row in session.scalars(select(CreditLedger).order_by(CreditLedger.idempotency_key))
    ]
    reservations = [
        (row.job_id, row.user_id, row.amount, row.status, row.settled_amount)
        for row in session.scalars(select(CreditReservation).order_by(CreditReservation.job_id))
    ]
    return accounts, ledger, reservations


def _codes(session: Session, user: User) -> set[str]:
    report = CreditReconciliation(session).reconcile(user)
    return {item.code for item in report.discrepancies}


def test_credit_migrations_remain_frozen() -> None:
    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_heads() == [EXPECTED_ALEMBIC_HEAD]
    assert EXPECTED_ALEMBIC_HEAD == "0008_job_credit_foreign_keys"
    migration_6 = Path("alembic/versions/0006_credit_integrity.py").read_text(encoding="utf-8")
    migration_7 = Path("alembic/versions/0007_credit_service_hardening.py").read_text(encoding="utf-8")
    migration_8 = Path("alembic/versions/0008_job_credit_foreign_keys.py").read_text(encoding="utf-8")
    assert "docuflow.billing" not in migration_6
    assert "docuflow.billing" not in migration_7
    assert "docuflow.billing" not in migration_8
    assert "trg_credit_ledger_append_only" in migration_7
    assert 'ondelete="RESTRICT"' in migration_7
    assert 'down_revision: str | None = "0007_credit_service_hardening"' in migration_8
    assert "NOT VALID" in migration_8
    assert "UPDATE credit_ledger" not in migration_8
    assert "DELETE FROM credit_ledger" not in migration_8
    assert "UPDATE credit_reservations" not in migration_8
    assert "DELETE FROM credit_reservations" not in migration_8


def test_normal_lifecycle_and_multiple_holds_reconcile(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    service.reserve(user, 5, job_id="job-active")
    service.reserve(user, 4, job_id="job-release")
    service.refund_reservation(user, 4, job_id="job-release")
    service.reserve(user, 3, job_id="job-settle")
    service.settle(user, 3, job_id="job-settle")
    session.commit()

    before = _snapshot(session)
    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.balance == 17
    assert report.reserved == 5
    assert report.available == 12
    assert report.ledger_total == 17
    assert report.active_hold_total == 5
    assert _snapshot(session) == before


def test_successful_job_settlement_stays_consistent() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    job = _job(session, user, "job-done", status="processing", credits=6)
    service.reserve(user, job.credits_reserved, job_id=job.id)
    completed = complete_job_if_processing(session, job.id, result_payload={"ok": True})
    assert completed.claimed
    service.settle(user, job.credits_reserved, job_id=job.id)
    job.credits_settled = job.credits_reserved
    session.commit()

    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.balance == 14
    assert report.reserved == 0
    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "completed"
    assert stored.credits_settled == 6


def test_failed_job_release_stays_consistent() -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    job = _job(session, user, "job-fail", status="processing", credits=5)
    service.reserve(user, job.credits_reserved, job_id=job.id)
    session.commit()
    result = fail_job_and_refund(session, job.id, code="internal_error", message="Processing failed.")
    assert result.claimed
    assert result.refund is not None
    assert result.refund.released == 5

    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.balance == 20
    assert report.reserved == 0
    stored = session.get(Job, job.id)
    assert stored is not None
    assert stored.status == "failed"


def test_cancelled_job_release_stays_consistent(tmp_path: Path) -> None:
    session = _session()
    user = _user(session)
    service = CreditService(session)
    service.ensure_account(user)
    job = _job(session, user, "job-cancel", status="queued", credits=4)
    service.reserve(user, job.credits_reserved, job_id=job.id)
    session.commit()
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url=f"sqlite+pysqlite:///{tmp_path / 'unused.db'}",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
    )
    documents = DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings)
    cancelled = JobService(session, documents, settings).cancel(user, job.id)
    assert cancelled.status == "cancelled"

    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.balance == 20
    assert report.reserved == 0


def test_historical_settlement_without_a_reservation_row_is_consistent() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=15,
            reserved=0,
            period_allowance=20,
            period_used=5,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:old-job", job_id="old-job")
    _ledger(session, user, amount=-5, entry_type="settle", key="settle:old-job", job_id="old-job")
    _ledger(session, user, amount=0, entry_type="release_reserve", key="release-settle:old-job", job_id="old-job")

    report = CreditReconciliation(session).reconcile(user)
    assert report.consistent
    assert report.reservation_count == 0
    assert report.ledger_total == 15


def test_unposted_ledger_entry_is_a_balance_mismatch() -> None:
    session = _session()
    user = _user(session)
    CreditService(session).ensure_account(user)
    session.commit()
    before = _snapshot(session)
    CreditWalletService(session).append_entry(
        user,
        LedgerEntryDraft(
            entry_type=LedgerEntryType.GRANT,
            amount=5,
            idempotency_key="unposted-grant",
            description="Unposted grant",
        ),
    )
    session.commit()
    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {DiscrepancyKind.BALANCE_MISMATCH}
    assert "balance_mismatch" in _codes(session, user)
    assert report.balance == 20
    assert report.ledger_total == 25
    assert _snapshot(session)[0] == before[0]


def test_missing_reserve_ledger_reference() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=20,
            reserved=5,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="grant", key="grant-marker:job-missing", job_id="job-missing")
    _reservation(session, user, "job-missing", amount=5, status="active")

    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {DiscrepancyKind.MISSING_LEDGER_REFERENCE}
    assert "missing_ledger:reserve" in _codes(session, user)


def test_duplicate_job_ledger_reference() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=20,
            reserved=5,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:job-dup", job_id="job-dup")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:job-dup:again", job_id="job-dup")
    _reservation(session, user, "job-dup", amount=5, status="active")

    assert "duplicate_ledger:reserve" in _codes(session, user)


def test_duplicate_monthly_grant_reference() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    month = now.strftime("%Y-%m")
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=40,
            reserved=0,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{month}")
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{month}-01")

    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {DiscrepancyKind.DUPLICATE_LEDGER_REFERENCE}
    assert f"duplicate_monthly_grant:{month}" in _codes(session, user)


def test_orphan_reservation_and_reserved_mismatch() -> None:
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
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _reservation(session, user, "job-orphan", amount=5, status="active")

    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {
        DiscrepancyKind.ORPHAN_RESERVATION,
        DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION,
    }


def test_open_hold_marker_without_a_reservation_is_unreconciled() -> None:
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
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:job-open", job_id="job-open")

    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION}
    assert "open_hold_without_reservation" in _codes(session, user)


def test_settled_reservation_with_the_wrong_amount_is_invalid() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=17,
            reserved=0,
            period_allowance=20,
            period_used=3,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:job-bad", job_id="job-bad")
    _ledger(session, user, amount=-3, entry_type="settle", key="settle:job-bad", job_id="job-bad")
    _ledger(session, user, amount=0, entry_type="release_reserve", key="release-settle:job-bad", job_id="job-bad")
    _reservation(session, user, "job-bad", amount=5, status="settled", settled_amount=3)

    assert "settled_amount" in _codes(session, user)
    assert DiscrepancyKind.INVALID_RESERVATION_STATE in CreditReconciliation(session).reconcile(user).kinds()


def test_short_refund_leaves_a_reserved_mismatch_and_a_valid_terminal_hold() -> None:
    session = _session()
    user = _user(session)
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=user.id,
            balance=20,
            reserved=2,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, user, amount=20, entry_type="grant", key=f"grant:{user.id}:{now.strftime('%Y-%m')}")
    _ledger(session, user, amount=0, entry_type="reserve", key="reserve:job-short", job_id="job-short")
    _ledger(session, user, amount=0, entry_type="refund_reserve", key="refund:job-short", job_id="job-short")
    _reservation(session, user, "job-short", amount=5, status="refunded")

    report = CreditReconciliation(session).reconcile(user)
    assert report.kinds() == {DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION}
    assert "reserved_hold_mismatch" in _codes(session, user)


def test_reconciliation_does_not_grant_or_write() -> None:
    session = _session()
    user = _user(session)
    assert session.get(CreditAccount, user.id) is None
    before_ledger = session.scalar(select(func.count()).select_from(CreditLedger))
    report = CreditReconciliation(session).reconcile(user)
    session.commit()
    assert report.consistent
    assert report.wallet_present is False
    assert session.get(CreditAccount, user.id) is None
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == before_ledger
    assert not session.new
    assert not session.dirty
    assert not session.deleted


def test_reconciliation_stays_inside_the_tenant() -> None:
    session = _session()
    owner = _user(session)
    other = _add_user(session, "other@example.com")
    now = datetime.now(UTC)
    for person, balance in ((owner, 20), (other, 7)):
        session.add(
            CreditAccount(
                user_id=person.id,
                balance=balance,
                reserved=0,
                period_allowance=balance,
                period_used=0,
                version=1,
                period_start=now,
            )
        )
    session.commit()
    _ledger(session, owner, amount=20, entry_type="grant", key=f"grant:{owner.id}:{now.strftime('%Y-%m')}")
    _ledger(session, other, amount=9, entry_type="grant", key=f"grant:{other.id}:{now.strftime('%Y-%m')}")
    _ledger(session, other, amount=-2, entry_type="settle", key="settle:other-job", job_id="other-job")
    _reservation(session, other, "other-hold", amount=4, status="active")

    report = CreditReconciliation(session).reconcile(owner)
    assert report.consistent
    assert report.balance == 20
    assert report.ledger_total == 20
    assert report.reservation_count == 0
    assert all(item.job_id != "other-job" and item.job_id != "other-hold" for item in report.discrepancies)

    other_report = CreditReconciliation(session).reconcile(other)
    assert other_report.balance == 7
    assert other_report.ledger_total == 7
    assert DiscrepancyKind.ORPHAN_RESERVATION in other_report.kinds()
    assert "other-hold" in {item.job_id for item in other_report.discrepancies}
    assert "other-job" not in {item.job_id for item in report.discrepancies}


def test_ledger_for_another_wallets_reservation_is_unreconciled() -> None:
    session = _session()
    owner = _user(session)
    other = _add_user(session, "other@example.com")
    now = datetime.now(UTC)
    session.add(
        CreditAccount(
            user_id=owner.id,
            balance=20,
            reserved=0,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.add(
        CreditAccount(
            user_id=other.id,
            balance=20,
            reserved=5,
            period_allowance=20,
            period_used=0,
            version=1,
            period_start=now,
        )
    )
    session.commit()
    _ledger(session, owner, amount=20, entry_type="grant", key=f"grant:{owner.id}:{now.strftime('%Y-%m')}")
    _ledger(session, owner, amount=0, entry_type="reserve", key="reserve:shared-job", job_id="shared-job")
    _ledger(session, other, amount=20, entry_type="grant", key=f"grant:{other.id}:{now.strftime('%Y-%m')}")
    _reservation(session, other, "shared-job", amount=5, status="active")
    _ledger(session, other, amount=0, entry_type="reserve", key="reserve:shared-job:other", job_id="shared-job")

    report = CreditReconciliation(session).reconcile(owner)
    assert "foreign_reservation" in _codes(session, owner)
    assert all(item.code != "orphan_reservation" for item in report.discrepancies)
    assert all("other" not in item.code for item in report.discrepancies)
