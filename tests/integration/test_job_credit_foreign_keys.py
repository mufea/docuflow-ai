"""Isolated PostgreSQL coverage for migration 0008.

Fixtures are synthetic. Historical orphan ledger rows are inserted and then
left unchanged. Reservation mismatches abort the upgrade.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from docuflow.config import Settings
from docuflow.exceptions import ConflictError
from docuflow.models import CreditLedger, Document, Job, StorageDeletion, User
from docuflow.security.passwords import hash_password
from docuflow.services.documents import DocumentService
from docuflow.services.jobs import JobService
from docuflow.storage.filesystem import FilesystemStorage
from tests.integration.test_migrations import isolated_empty_database

pytestmark = pytest.mark.integration

PREVIOUS_REVISION = "0007_credit_service_hardening"
HEAD_REVISION = "0008_job_credit_foreign_keys"
ORPHAN_COUNT = 153
USER_ID = "a" * 32
OTHER_USER_ID = "b" * 32
HELD_JOB_ID = "c" * 32
LEDGER_JOB_ID = "d" * 32
FREE_JOB_ID = "e" * 32
NULL_LEDGER_ID = "f" * 32
LINKED_LEDGER_ID = "1" * 32
SEEDED_AT = datetime(2020, 1, 15, 8, 0, tzinfo=UTC)
RESERVATION_FK = "FOREIGN KEY (job_id, user_id) REFERENCES jobs(id, user_id) ON DELETE RESTRICT"
LEDGER_FK = f"{RESERVATION_FK} NOT VALID"


def _revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def _ledger_snapshot(connection: object) -> list[tuple[object, ...]]:
    rows = connection.execute(  # type: ignore[attr-defined]
        text(
            "SELECT id, user_id, amount, entry_type, job_id, idempotency_key, created_at FROM credit_ledger ORDER BY id"
        )
    )
    return [tuple(row) for row in rows]


def _reservation_snapshot(connection: object) -> list[tuple[object, ...]]:
    rows = connection.execute(  # type: ignore[attr-defined]
        text(
            "SELECT job_id, user_id, amount, status, settled_amount, created_at, updated_at "
            "FROM credit_reservations ORDER BY job_id"
        )
    )
    return [tuple(row) for row in rows]


def _wallet_snapshot(connection: object) -> list[tuple[object, ...]]:
    rows = connection.execute(  # type: ignore[attr-defined]
        text(
            "SELECT user_id, balance, reserved, period_allowance, period_used, version "
            "FROM credit_accounts ORDER BY user_id"
        )
    )
    return [tuple(row) for row in rows]


def _constraint(connection: object, name: str, table: str) -> tuple[bool, str] | None:
    row = connection.execute(  # type: ignore[attr-defined]
        text(
            "SELECT convalidated, pg_get_constraintdef(oid) "
            "FROM pg_constraint "
            "WHERE conname = :name AND conrelid = CAST(:table AS regclass)"
        ),
        {"name": name, "table": table},
    ).one_or_none()
    if row is None:
        return None
    return bool(row[0]), str(row[1])


def _insert_user(connection: object, user_id: str, email: str) -> None:
    connection.execute(  # type: ignore[attr-defined]
        text("INSERT INTO users (id, email, password_hash, name) VALUES (:id, :email, 'hash', 'Credit')"),
        {"id": user_id, "email": email},
    )


def _insert_job(connection: object, job_id: str, user_id: str, *, status: str = "completed") -> None:
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO jobs ("
            "id, user_id, operation, status, progress, params, input_document_ids, "
            "result_document_ids, result_payload, credits_reserved, credits_settled, attempt"
            ") VALUES ("
            ":id, :user_id, 'merge', :status, 100, "
            "CAST('{}' AS json), CAST('[]' AS json), CAST('[]' AS json), CAST('{}' AS json), "
            "0, 0, 0)"
        ),
        {"id": job_id, "user_id": user_id, "status": status},
    )


def _insert_ledger(
    connection: object,
    *,
    ledger_id: str,
    user_id: str,
    job_id: str | None,
    idempotency_key: str,
    amount: int = 1,
) -> None:
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO credit_ledger "
            "(id, user_id, amount, entry_type, job_id, description, idempotency_key, created_at) "
            "VALUES (:id, :user_id, :amount, 'grant', :job_id, 'historical', :key, :created_at)"
        ),
        {
            "id": ledger_id,
            "user_id": user_id,
            "amount": amount,
            "job_id": job_id,
            "key": idempotency_key,
            "created_at": SEEDED_AT,
        },
    )


def _seed_history(connection: object) -> None:
    _insert_user(connection, USER_ID, "owner@example.com")
    _insert_user(connection, OTHER_USER_ID, "other@example.com")
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO credit_accounts (user_id, balance, reserved, period_allowance, period_used) "
            "VALUES (:id, 40, 0, 20, 0)"
        ),
        {"id": USER_ID},
    )
    _insert_job(connection, HELD_JOB_ID, USER_ID)
    _insert_job(connection, LEDGER_JOB_ID, USER_ID)
    _insert_job(connection, FREE_JOB_ID, USER_ID)
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO credit_reservations "
            "(job_id, user_id, amount, status, settled_amount, created_at, updated_at) "
            "VALUES (:job_id, :user_id, 4, 'active', 0, :created_at, :created_at)"
        ),
        {"job_id": HELD_JOB_ID, "user_id": USER_ID, "created_at": SEEDED_AT},
    )
    _insert_ledger(
        connection,
        ledger_id=LINKED_LEDGER_ID,
        user_id=USER_ID,
        job_id=LEDGER_JOB_ID,
        idempotency_key="grant:linked-job",
    )
    _insert_ledger(
        connection,
        ledger_id=NULL_LEDGER_ID,
        user_id=USER_ID,
        job_id=None,
        idempotency_key="grant:null-job",
    )
    connection.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO credit_ledger "
            "(id, user_id, amount, entry_type, job_id, description, idempotency_key, created_at) "
            "SELECT :prefix || lpad(item::text, 31, '0'), :user_id, 1, 'grant', "
            ":missing_prefix || lpad(item::text, 31, '0'), 'historical orphan', "
            "'grant:orphan:' || item::text, :created_at "
            "FROM generate_series(1, :count) AS item"
        ),
        {
            "prefix": "o",
            "missing_prefix": "m",
            "user_id": USER_ID,
            "created_at": SEEDED_AT,
            "count": ORPHAN_COUNT,
        },
    )


def _assert_constraints(connection: object, *, present: bool) -> None:
    reservation = _constraint(connection, "fk_credit_reservation_job_restrict", "credit_reservations")
    ledger = _constraint(connection, "fk_credit_ledger_job_restrict", "credit_ledger")
    unique = _constraint(connection, "uq_jobs_id_user", "jobs")
    if not present:
        assert reservation is None
        assert ledger is None
        assert unique is None
        return
    assert reservation == (True, RESERVATION_FK)
    assert ledger == (False, LEDGER_FK)
    assert unique == (True, "UNIQUE (id, user_id)")


def test_job_credit_foreign_keys_upgrade_downgrade_and_reupgrade(pg_admin_url: str) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        command.upgrade(config, PREVIOUS_REVISION)
        assert _revision(engine) == PREVIOUS_REVISION
        with engine.begin() as connection:
            _seed_history(connection)
            before_ledger = _ledger_snapshot(connection)
            before_reservations = _reservation_snapshot(connection)
            before_wallets = _wallet_snapshot(connection)
        assert sum(1 for row in before_ledger if str(row[4]).startswith("m")) == ORPHAN_COUNT

        command.upgrade(config, HEAD_REVISION)
        assert _revision(engine) == HEAD_REVISION
        with engine.connect() as connection:
            _assert_constraints(connection, present=True)
            assert _ledger_snapshot(connection) == before_ledger
            assert _reservation_snapshot(connection) == before_reservations
            assert _wallet_snapshot(connection) == before_wallets
            trigger = connection.execute(
                text(
                    "SELECT COUNT(*) FROM pg_trigger "
                    "WHERE tgname = 'trg_credit_ledger_append_only' AND tgenabled <> 'D'"
                )
            ).scalar_one()
            assert trigger == 1

        orphan_id = "o" + f"{1:031d}"
        with pytest.raises(DBAPIError):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE credit_ledger SET description = 'changed' WHERE id = :id"),
                    {"id": orphan_id},
                )
        with pytest.raises(DBAPIError):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM credit_ledger WHERE id = :id"), {"id": orphan_id})

        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                _insert_ledger(
                    connection,
                    ledger_id="9" * 32,
                    user_id=USER_ID,
                    job_id="missing-job-id-not-present!!",
                    idempotency_key="grant:missing-job",
                )
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO credit_reservations (job_id, user_id, amount, status, settled_amount) "
                        "VALUES (:job_id, :user_id, 1, 'active', 0)"
                    ),
                    {"job_id": "missing-reservation-job!!!!", "user_id": USER_ID},
                )
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO credit_reservations (job_id, user_id, amount, status, settled_amount) "
                        "VALUES (:job_id, :user_id, 1, 'active', 0)"
                    ),
                    {"job_id": LEDGER_JOB_ID, "user_id": OTHER_USER_ID},
                )
        with engine.begin() as connection:
            _insert_ledger(
                connection,
                ledger_id="8" * 32,
                user_id=USER_ID,
                job_id=None,
                idempotency_key="grant:new-null-job",
            )
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM jobs WHERE id = :id"), {"id": HELD_JOB_ID})
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM jobs WHERE id = :id"), {"id": LEDGER_JOB_ID})
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM jobs WHERE id = :id"), {"id": FREE_JOB_ID})
            assert (
                connection.execute(
                    text("SELECT COUNT(*) FROM jobs WHERE id = :id"),
                    {"id": FREE_JOB_ID},
                ).scalar_one()
                == 0
            )

        with engine.connect() as connection:
            current_ledger = _ledger_snapshot(connection)
            assert [row for row in current_ledger if row[0] != "8" * 32] == before_ledger
            assert _reservation_snapshot(connection) == before_reservations
            assert _wallet_snapshot(connection) == before_wallets

        command.downgrade(config, PREVIOUS_REVISION)
        assert _revision(engine) == PREVIOUS_REVISION
        with engine.connect() as connection:
            _assert_constraints(connection, present=False)
            current_ledger = _ledger_snapshot(connection)
            assert [row for row in current_ledger if row[0] != "8" * 32] == before_ledger
            assert _reservation_snapshot(connection) == before_reservations
            assert _wallet_snapshot(connection) == before_wallets
            assert connection.execute(text("SELECT COUNT(*) FROM credit_reservations")).scalar_one() == 1

        command.upgrade(config, HEAD_REVISION)
        assert _revision(engine) == HEAD_REVISION
        with engine.connect() as connection:
            _assert_constraints(connection, present=True)
            current_ledger = _ledger_snapshot(connection)
            assert [row for row in current_ledger if row[0] != "8" * 32] == before_ledger
            assert _reservation_snapshot(connection) == before_reservations
            assert _wallet_snapshot(connection) == before_wallets


def test_reservation_preflight_blocks_upgrade_without_changing_rows(pg_admin_url: str) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        command.upgrade(config, PREVIOUS_REVISION)
        with engine.begin() as connection:
            _insert_user(connection, USER_ID, "blocked@example.com")
            connection.execute(
                text(
                    "INSERT INTO credit_reservations (job_id, user_id, amount, status, settled_amount) "
                    "VALUES (:job_id, :user_id, 3, 'active', 0)"
                ),
                {"job_id": "r" * 32, "user_id": USER_ID},
            )
            before_reservations = _reservation_snapshot(connection)
            before_ledger = _ledger_snapshot(connection)
        with pytest.raises(ProgrammingError, match="refusing validated foreign key and leaving rows unchanged"):
            command.upgrade(config, HEAD_REVISION)
        assert _revision(engine) == PREVIOUS_REVISION
        with engine.connect() as connection:
            assert _reservation_snapshot(connection) == before_reservations
            assert _ledger_snapshot(connection) == before_ledger
            _assert_constraints(connection, present=False)


def test_reservation_user_mismatch_blocks_upgrade_without_changing_rows(pg_admin_url: str) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        command.upgrade(config, PREVIOUS_REVISION)
        with engine.begin() as connection:
            _insert_user(connection, USER_ID, "owner-mismatch@example.com")
            _insert_user(connection, OTHER_USER_ID, "other-mismatch@example.com")
            _insert_job(connection, HELD_JOB_ID, USER_ID)
            connection.execute(
                text(
                    "INSERT INTO credit_reservations (job_id, user_id, amount, status, settled_amount) "
                    "VALUES (:job_id, :user_id, 3, 'active', 0)"
                ),
                {"job_id": HELD_JOB_ID, "user_id": OTHER_USER_ID},
            )
            before_reservations = _reservation_snapshot(connection)
        with pytest.raises(ProgrammingError, match="refusing validated foreign key and leaving rows unchanged"):
            command.upgrade(config, HEAD_REVISION)
        assert _revision(engine) == PREVIOUS_REVISION
        with engine.connect() as connection:
            assert _reservation_snapshot(connection) == before_reservations
            _assert_constraints(connection, present=False)


def test_database_rejects_job_deletion_and_rolls_back_document_changes(pg_admin_url: str, tmp_path: Path) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        command.upgrade(config, HEAD_REVISION)
        session = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)()
        try:
            user = User(
                id=USER_ID,
                email="delete@example.com",
                password_hash=hash_password("super-secret-1"),
                name="Delete",
            )
            session.add(user)
            session.flush()
            job = Job(
                id=HELD_JOB_ID,
                user_id=user.id,
                operation="merge",
                status="completed",
                credits_reserved=0,
                credits_settled=0,
            )
            document = Document(
                user_id=user.id,
                original_filename="result.pdf",
                content_type="application/pdf",
                kind="pdf",
                byte_size=4,
                storage_key="results/result.pdf",
                sha256="c" * 64,
                origin="job:merge",
                expires_at=SEEDED_AT,
            )
            session.add(job)
            session.add(document)
            session.flush()
            job.result_document_ids = [document.id]
            session.add(
                CreditLedger(
                    id=LINKED_LEDGER_ID,
                    user_id=user.id,
                    amount=1,
                    entry_type="grant",
                    description="linked",
                    idempotency_key="grant:delete-guard",
                    job_id=job.id,
                    created_at=SEEDED_AT,
                )
            )
            session.commit()
            document_id = document.id
            settings = Settings(
                env="test",
                secret_key="test-secret-key-please-change",
                database_url="sqlite+pysqlite:///:memory:",
                storage_backend="filesystem",
                storage_local_path=str(tmp_path / "storage"),
                job_broker="inline",
            )
            service = JobService(
                session,
                DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings),
                settings,
            )
            with pytest.raises(ConflictError):
                service.remove(user, job.id)
            session.rollback()

            assert session.get(Job, job.id) is not None
            assert session.get(Document, document_id) is not None
            assert session.scalar(select(StorageDeletion.id)) is None

            service._require_no_financial_history = lambda _job: None  # type: ignore[method-assign]
            with pytest.raises(IntegrityError):
                service.remove(user, job.id)
            session.rollback()
            assert session.get(Job, job.id) is not None
            assert session.get(Document, document_id) is not None
            assert list(session.scalars(select(StorageDeletion))) == []
            assert session.get(CreditLedger, LINKED_LEDGER_ID) is not None
        finally:
            session.close()


def test_job_without_credit_history_can_be_removed(pg_admin_url: str, tmp_path: Path) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        command.upgrade(config, HEAD_REVISION)
        session = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)()
        try:
            user = User(
                id=USER_ID,
                email="plain@example.com",
                password_hash=hash_password("super-secret-1"),
                name="Plain",
            )
            session.add(user)
            session.flush()
            job = Job(
                id=FREE_JOB_ID,
                user_id=user.id,
                operation="merge",
                status="completed",
                credits_reserved=0,
                credits_settled=0,
            )
            document = Document(
                user_id=user.id,
                original_filename="plain.pdf",
                content_type="application/pdf",
                kind="pdf",
                byte_size=4,
                storage_key="results/plain.pdf",
                sha256="d" * 64,
                origin="job:merge",
                expires_at=SEEDED_AT,
            )
            session.add(job)
            session.add(document)
            session.flush()
            job.result_document_ids = [document.id]
            session.commit()
            document_id = document.id
            settings = Settings(
                env="test",
                secret_key="test-secret-key-please-change",
                database_url="sqlite+pysqlite:///:memory:",
                storage_backend="filesystem",
                storage_local_path=str(tmp_path / "storage"),
                job_broker="inline",
            )
            service = JobService(
                session,
                DocumentService(session, FilesystemStorage(tmp_path / "storage"), settings),
                settings,
            )
            service.remove(user, job.id)
            assert session.get(Job, job.id) is None
            assert session.get(Document, document_id) is None
        finally:
            session.close()
