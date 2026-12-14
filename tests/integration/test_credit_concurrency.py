from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.reconcile import CreditReconciliation
from docuflow.config import Settings
from docuflow.exceptions import ConflictError, InsufficientCreditsError
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Document, Job, User
from docuflow.services.documents import DocumentService
from docuflow.services.jobs import JobService
from docuflow.storage.filesystem import FilesystemStorage

pytestmark = pytest.mark.integration


def _user(session: Session) -> User:
    user = session.scalar(select(User))
    assert user is not None
    return user


def _account(session: Session, user_id: str) -> CreditAccount:
    session.expire_all()
    account = session.get(CreditAccount, user_id)
    assert account is not None
    return account


def _owned_job(session: Session, user: User, job_id: str) -> Job:
    job = Job(id=job_id, user_id=user.id, operation="extract_text", status="queued")
    session.add(job)
    session.commit()
    return job


def _document(session: Session, user: User) -> Document:
    document = Document(
        user_id=user.id,
        original_filename="a.pdf",
        content_type="application/pdf",
        kind="pdf",
        byte_size=100,
        page_count=1,
        storage_key="objects/a.pdf",
        sha256="b" * 64,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(document)
    session.commit()
    return document


def test_postgres_concurrent_reserves_cannot_overspend(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    CreditService(pg_session).ensure_account(user)
    _owned_job(pg_session, user, "job-left")
    _owned_job(pg_session, user, "job-right")
    pg_session.commit()
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []
    outcomes: list[str] = []

    def worker(job_id: str) -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            CreditService(session).reserve(local_user, 15, job_id=job_id)
            session.commit()
            outcomes.append(job_id)
        except InsufficientCreditsError:
            session.rollback()
            outcomes.append("refused")
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [
        threading.Thread(target=worker, args=("job-left",)),
        threading.Thread(target=worker, args=("job-right",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert outcomes.count("refused") == 1
    assert len(outcomes) == 2
    account = _account(pg_session, user_id)
    assert account.balance == 20
    assert account.reserved == 15
    holds = list(pg_session.scalars(select(CreditReservation).where(CreditReservation.user_id == user_id)))
    assert len(holds) == 1
    assert holds[0].status == "active"
    assert holds[0].amount == 15
    report = CreditReconciliation(pg_session).reconcile(pg_session.get(User, user_id))
    assert report.consistent


def test_postgres_concurrent_reserve_of_one_job_is_one_hold(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    CreditService(pg_session).ensure_account(user)
    _owned_job(pg_session, user, "job-same")
    pg_session.commit()
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            CreditService(session).reserve(local_user, 6, job_id="job-same")
            session.commit()
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    account = _account(pg_session, user_id)
    assert account.balance == 20
    assert account.reserved == 6
    assert pg_session.scalar(select(func.count()).select_from(CreditReservation)) == 1
    assert (
        pg_session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "reserve:job-same")
        )
        == 1
    )


def test_postgres_concurrent_settlement_charges_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    credits = CreditService(pg_session)
    credits.ensure_account(user)
    _owned_job(pg_session, user, "job-settle")
    credits.reserve(user, 6, job_id="job-settle")
    pg_session.commit()
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            CreditService(session).settle(local_user, 6, job_id="job-settle")
            session.commit()
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    account = _account(pg_session, user_id)
    assert account.balance == 14
    assert account.reserved == 0
    assert (
        pg_session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-settle")
        )
        == 1
    )


def test_postgres_concurrent_opening_grant_is_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            CreditService(session).ensure_account(local_user)
            session.commit()
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    account = _account(pg_session, user_id)
    assert account.balance == 20
    assert account.reserved == 0
    grants = pg_session.scalar(
        select(func.count())
        .select_from(CreditLedger)
        .where(CreditLedger.user_id == user_id, CreditLedger.entry_type == "grant")
    )
    assert grants == 1


def test_postgres_concurrent_same_grant_is_once_and_distinct_grants_both_apply(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    CreditService(pg_session).ensure_account(user)
    pg_session.commit()
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker(key: str) -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            CreditService(session).grant(local_user, 10, reason="bonus", idempotency_key=key)
            session.commit()
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    same = [threading.Thread(target=worker, args=("bonus-same",)) for _ in range(2)]
    for thread in same:
        thread.start()
    for thread in same:
        thread.join(timeout=10)
    assert errors == []
    assert _account(pg_session, user_id).balance == 30

    barrier = threading.Barrier(2)
    distinct = [
        threading.Thread(target=worker, args=("bonus-a",)),
        threading.Thread(target=worker, args=("bonus-b",)),
    ]
    for thread in distinct:
        thread.start()
    for thread in distinct:
        thread.join(timeout=10)
    assert errors == []
    assert _account(pg_session, user_id).balance == 50


def test_postgres_concurrent_job_create_reserves_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session], tmp_path
) -> None:
    user = _user(pg_session)
    CreditService(pg_session).ensure_account(user)
    document = _document(pg_session, user)
    pg_session.commit()
    user_id = user.id
    document_id = document.id
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
    )
    barrier = threading.Barrier(2)
    job_ids: list[str] = []
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            local_user = session.get(User, user_id)
            assert local_user is not None
            documents = DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings)
            job = JobService(session, documents, settings).create(
                local_user,
                operation="merge",
                document_ids=[document_id],
                params={},
                idempotency_key="create-once",
            )
            job_ids.append(job.id)
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert len(set(job_ids)) == 1
    account = _account(pg_session, user_id)
    assert account.balance == 20
    assert account.reserved == 1
    assert pg_session.scalar(select(func.count()).select_from(Job)) == 1


def test_postgres_duplicate_job_claim_settles_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    credits = CreditService(pg_session)
    credits.ensure_account(user)
    job = Job(user_id=user.id, operation="extract_text", status="queued", credits_reserved=3)
    pg_session.add(job)
    pg_session.commit()
    credits.reserve(user, 3, job_id=job.id)
    pg_session.commit()
    job_id = job.id
    user_id = user.id
    barrier = threading.Barrier(2)
    claimed: list[int] = []
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            result = session.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == "queued")
                .values(status="processing", attempt=Job.attempt + 1)
            )
            session.commit()
            rowcount = int(getattr(result, "rowcount", 0) or 0)
            claimed.append(rowcount)
            if rowcount == 1:
                local_user = session.get(User, user_id)
                assert local_user is not None
                CreditService(session).settle(local_user, 3, job_id=job_id)
                stored = session.get(Job, job_id)
                assert stored is not None
                stored.credits_settled = 3
                session.commit()
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert sorted(claimed) == [0, 1]
    account = _account(pg_session, user_id)
    assert account.balance == 17
    assert account.reserved == 0
    settle_key = f"settle:{job_id}"
    settles = pg_session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == settle_key)
    )
    assert settles == 1


def test_postgres_refund_rollback_restores_the_hold(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    credits = CreditService(pg_session)
    credits.ensure_account(user)
    _owned_job(pg_session, user, "job-refund-roll")
    credits.reserve(user, 5, job_id="job-refund-roll")
    pg_session.commit()
    user_id = user.id
    other = pg_session_factory()
    try:
        local_user = other.get(User, user_id)
        assert local_user is not None
        result = CreditService(other).refund_reservation(local_user, 5, job_id="job-refund-roll")
        assert result.released == 5
        other.rollback()
    finally:
        other.close()
    account = _account(pg_session, user_id)
    assert account.balance == 20
    assert account.reserved == 5
    reservation = pg_session.get(CreditReservation, "job-refund-roll")
    assert reservation is not None
    assert reservation.status == "active"
    refunds = pg_session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "refund:job-refund-roll")
    )
    assert refunds == 0


def test_postgres_conflicting_settlement_amount_does_not_charge_again(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = _user(pg_session)
    credits = CreditService(pg_session)
    credits.ensure_account(user)
    _owned_job(pg_session, user, "job-conflict")
    credits.reserve(user, 6, job_id="job-conflict")
    credits.settle(user, 6, job_id="job-conflict")
    pg_session.commit()
    user_id = user.id
    other = pg_session_factory()
    try:
        local_user = other.get(User, user_id)
        assert local_user is not None
        with pytest.raises(ConflictError):
            CreditService(other).settle(local_user, 4, job_id="job-conflict")
        other.rollback()
    finally:
        other.close()
    account = _account(pg_session, user_id)
    assert account.balance == 14
    assert (
        pg_session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == "settle:job-conflict")
        )
        == 1
    )
