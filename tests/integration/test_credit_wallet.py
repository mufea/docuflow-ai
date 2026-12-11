from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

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
