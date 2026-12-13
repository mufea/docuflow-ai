from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.integration.test_migrations import isolated_empty_database

pytestmark = pytest.mark.integration

PREVIOUS_REVISION = "0005_invoice_domain"
HEAD_REVISION = "0006_credit_integrity"
USER_ID = "a" * 32
LEDGER_ID = "b" * 32


def test_credit_integrity_migration_upgrades_and_downgrades(pg_admin_url: str) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        from alembic import command

        command.upgrade(config, PREVIOUS_REVISION)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, name) "
                    "VALUES (:id, 'wallet@example.com', 'hash', 'Wallet')"
                ),
                {"id": USER_ID},
            )
            connection.execute(
                text(
                    "INSERT INTO credit_accounts (user_id, balance, reserved, period_allowance, period_used) "
                    "VALUES (:id, 4, 1, 0, 0)"
                ),
                {"id": USER_ID},
            )
            connection.execute(
                text(
                    "INSERT INTO credit_ledger (id, user_id, amount, entry_type, description, idempotency_key) "
                    "VALUES (:id, :user_id, 4, 'grant', 'opening', 'grant:opening')"
                ),
                {"id": LEDGER_ID, "user_id": USER_ID},
            )

        command.upgrade(config, HEAD_REVISION)
        inspector = inspect(engine)
        account_columns = {column["name"] for column in inspector.get_columns("credit_accounts")}
        assert "created_at" in account_columns
        account_checks = {item["name"] for item in inspector.get_check_constraints("credit_accounts")}
        assert "ck_credit_account_balance_nonnegative" in account_checks
        assert "ck_credit_account_available_nonnegative" in account_checks
        ledger_checks = {item["name"] for item in inspector.get_check_constraints("credit_ledger")}
        assert "ck_credit_ledger_entry_type" in ledger_checks
        assert "ck_credit_ledger_amount_sign" in ledger_checks
        index_names = {item["name"] for item in inspector.get_indexes("credit_ledger")}
        assert "ix_credit_ledger_job_id" in index_names
        assert "ix_credit_ledger_user_created" in index_names

        with engine.connect() as connection:
            stored = connection.execute(
                text("SELECT balance, reserved, created_at IS NOT NULL FROM credit_accounts WHERE user_id = :id"),
                {"id": USER_ID},
            ).one()
            assert stored[0] == 4
            assert stored[1] == 1
            assert stored[2] is True

        def reject(statement: str, params: dict[str, str]) -> None:
            with engine.begin() as connection:
                connection.execute(text(statement), params)

        with pytest.raises(IntegrityError):
            reject("UPDATE credit_accounts SET balance = -1 WHERE user_id = :id", {"id": USER_ID})
        with pytest.raises(IntegrityError):
            reject(
                "INSERT INTO credit_ledger (id, user_id, amount, entry_type, description, idempotency_key) "
                "VALUES (:id, :user_id, 1, 'grant', 'missing tenant', 'grant:missing')",
                {"id": "c" * 32, "user_id": "d" * 32},
            )

        command.downgrade(config, PREVIOUS_REVISION)
        inspector = inspect(engine)
        account_columns = {column["name"] for column in inspector.get_columns("credit_accounts")}
        assert "created_at" not in account_columns
        assert inspector.get_check_constraints("credit_accounts") == []
        assert inspector.get_check_constraints("credit_ledger") == []
        index_names = {item["name"] for item in inspector.get_indexes("credit_ledger")}
        assert "ix_credit_ledger_user_created" not in index_names
        assert "ix_credit_ledger_job_id" not in index_names
        with engine.begin() as connection:
            surviving = connection.execute(
                text(
                    "SELECT accounts.balance, ledger.amount, ledger.description "
                    "FROM credit_accounts AS accounts "
                    "JOIN credit_ledger AS ledger ON ledger.user_id = accounts.user_id "
                    "WHERE accounts.user_id = :id"
                ),
                {"id": USER_ID},
            ).one()
            assert surviving.balance == 4
            assert surviving.amount == 4
            assert surviving.description == "opening"
            connection.execute(
                text("UPDATE credit_accounts SET balance = -1 WHERE user_id = :id"),
                {"id": USER_ID},
            )


def test_credit_service_migration_adds_reservations_and_ledger_lock(pg_admin_url: str) -> None:
    with isolated_empty_database(pg_admin_url) as (engine, config, _url):
        from alembic import command

        command.upgrade(config, HEAD_REVISION)
        job_id = "c" * 32
        settled_job_id = "e" * 32
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, name) "
                    "VALUES (:id, 'reserve@example.com', 'hash', 'Reserve')"
                ),
                {"id": USER_ID},
            )
            connection.execute(
                text(
                    "INSERT INTO credit_accounts (user_id, balance, reserved, period_allowance, period_used) "
                    "VALUES (:id, 10, 3, 0, 0)"
                ),
                {"id": USER_ID},
            )
            connection.execute(
                text(
                    "INSERT INTO credit_ledger "
                    "(id, user_id, amount, entry_type, job_id, description, idempotency_key) "
                    "VALUES (:id, :user_id, 0, 'reserve', :job_id, 'Reserved 3 credits', :key)"
                ),
                {"id": LEDGER_ID, "user_id": USER_ID, "job_id": job_id, "key": f"reserve:{job_id}"},
            )
            connection.execute(
                text(
                    "INSERT INTO jobs ("
                    "id, user_id, operation, status, progress, params, input_document_ids, "
                    "result_document_ids, result_payload, credits_reserved, credits_settled, attempt"
                    ") VALUES ("
                    ":id, :user_id, 'extract_text', 'processing', 0, "
                    "CAST('{}' AS json), CAST('[]' AS json), CAST('[]' AS json), CAST('{}' AS json), "
                    "3, 0, 0)"
                ),
                {"id": job_id, "user_id": USER_ID},
            )
            connection.execute(
                text(
                    "INSERT INTO jobs ("
                    "id, user_id, operation, status, progress, params, input_document_ids, "
                    "result_document_ids, result_payload, credits_reserved, credits_settled, attempt"
                    ") VALUES ("
                    ":id, :user_id, 'extract_text', 'completed', 0, "
                    "CAST('{}' AS json), CAST('[]' AS json), CAST('[]' AS json), CAST('{}' AS json), "
                    "3, 3, 0)"
                ),
                {"id": settled_job_id, "user_id": USER_ID},
            )

        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert "credit_reservations" in set(inspector.get_table_names())
        reservation_checks = {item["name"] for item in inspector.get_check_constraints("credit_reservations")}
        assert "ck_credit_reservation_amount_nonnegative" in reservation_checks
        assert "ck_credit_reservation_status" in reservation_checks
        ledger_fk = next(
            item for item in inspector.get_foreign_keys("credit_ledger") if item["constrained_columns"] == ["user_id"]
        )
        assert ledger_fk["options"].get("ondelete") == "RESTRICT"
        reservation_fk = next(
            item
            for item in inspector.get_foreign_keys("credit_reservations")
            if item["constrained_columns"] == ["user_id"]
        )
        assert reservation_fk["options"].get("ondelete") == "RESTRICT"
        with engine.connect() as connection:
            stored = connection.execute(
                text("SELECT user_id, amount, status, settled_amount FROM credit_reservations WHERE job_id = :id"),
                {"id": job_id},
            ).one()
            assert stored.user_id == USER_ID
            assert stored.amount == 3
            assert stored.status == "active"
            assert stored.settled_amount == 0
            skipped = connection.execute(
                text("SELECT COUNT(*) FROM credit_reservations WHERE job_id = :id"),
                {"id": settled_job_id},
            ).scalar_one()
            assert skipped == 0
            trigger = connection.execute(
                text("SELECT COUNT(*) FROM pg_trigger WHERE tgname = 'trg_credit_ledger_append_only'")
            ).scalar_one()
            assert trigger == 1

        with pytest.raises(DBAPIError):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE credit_ledger SET description = 'changed' WHERE id = :id"),
                    {"id": LEDGER_ID},
                )
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": USER_ID})

        command.downgrade(config, HEAD_REVISION)
        inspector = inspect(engine)
        assert "credit_reservations" not in set(inspector.get_table_names())
        ledger_fk = next(
            item for item in inspector.get_foreign_keys("credit_ledger") if item["constrained_columns"] == ["user_id"]
        )
        assert ledger_fk["options"].get("ondelete") == "CASCADE"
        with engine.connect() as connection:
            trigger = connection.execute(
                text("SELECT COUNT(*) FROM pg_trigger WHERE tgname = 'trg_credit_ledger_append_only'")
            ).scalar_one()
            assert trigger == 0
