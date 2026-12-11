"""credit wallet constraints and append-only ledger checks

Revision ID: 0006_credit_integrity
Revises: 0005_invoice_domain
Create Date: 2026-12-11
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from docuflow.billing.domain import LEDGER_AMOUNT_SQL, LEDGER_ENTRY_TYPE_SQL

revision: str = "0006_credit_integrity"
down_revision: str | None = "0005_invoice_domain"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACCOUNT_CHECKS = (
    ("ck_credit_account_balance_nonnegative", "balance >= 0"),
    ("ck_credit_account_reserved_nonnegative", "reserved >= 0"),
    ("ck_credit_account_available_nonnegative", "reserved <= balance"),
    ("ck_credit_account_period_allowance_nonnegative", "period_allowance >= 0"),
    ("ck_credit_account_period_used_nonnegative", "period_used >= 0"),
    ("ck_credit_account_version_positive", "version >= 1"),
)
_LEDGER_CHECKS = (
    ("ck_credit_ledger_entry_type", LEDGER_ENTRY_TYPE_SQL),
    ("ck_credit_ledger_amount_sign", LEDGER_AMOUNT_SQL),
)


def upgrade() -> None:
    op.add_column(
        "credit_accounts",
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for name, expression in _ACCOUNT_CHECKS:
        op.create_check_constraint(name, "credit_accounts", expression)
    for name, expression in _LEDGER_CHECKS:
        op.create_check_constraint(name, "credit_ledger", expression)
    op.create_index("ix_credit_ledger_job_id", "credit_ledger", ["job_id"])
    op.create_index("ix_credit_ledger_user_created", "credit_ledger", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_credit_ledger_user_created", table_name="credit_ledger")
    op.drop_index("ix_credit_ledger_job_id", table_name="credit_ledger")
    for name, _expression in reversed(_LEDGER_CHECKS):
        op.drop_constraint(name, "credit_ledger", type_="check")
    for name, _expression in reversed(_ACCOUNT_CHECKS):
        op.drop_constraint(name, "credit_accounts", type_="check")
    op.drop_column("credit_accounts", "created_at")
