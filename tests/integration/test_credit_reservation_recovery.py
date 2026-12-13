from __future__ import annotations

import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.ledger import CreditService
from docuflow.billing.recovery import CreditReservationRecovery
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, User

pytestmark = pytest.mark.integration


def test_postgres_concurrent_recovery_settles_once(
    pg_session: Session, pg_session_factory: sessionmaker[Session]
) -> None:
    user = pg_session.scalar(select(User))
    assert user is not None
    credits = CreditService(pg_session)
    credits.ensure_account(user)
    job = Job(user_id=user.id, operation="merge", status="queued", credits_reserved=5)
    pg_session.add(job)
    pg_session.commit()
    credits.reserve(user, 5, job_id=job.id)
    job.status = "completed"
    pg_session.commit()
    job_id = job.id
    user_id = user.id
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=5)
            CreditReservationRecovery(session).apply(job_id, commit=True)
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
    pg_session.expire_all()
    account = pg_session.get(CreditAccount, user_id)
    reservation = pg_session.get(CreditReservation, job_id)
    assert account is not None
    assert reservation is not None
    assert account.balance == 15
    assert account.reserved == 0
    assert reservation.status == "settled"
    settles = pg_session.scalar(
        select(func.count()).select_from(CreditLedger).where(CreditLedger.idempotency_key == f"settle:{job_id}")
    )
    assert settles == 1
