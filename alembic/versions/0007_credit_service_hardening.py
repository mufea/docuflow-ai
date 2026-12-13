"""per-job credit reservations and ledger immutability

Revision ID: 0007_credit_service_hardening
Revises: 0006_credit_integrity
Create Date: 2026-12-13

Frozen SQL. Do not import live domain expressions into this revision.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_credit_service_hardening"
down_revision: str | None = "0006_credit_integrity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEDGER_USER_FK = "fk_credit_ledger_user_restrict"
_RESERVATION_STATUS_SQL = "status IN ('active', 'refunded', 'settled')"
_ACTIVE_UNSETTLED_SQL = "(status = 'active' AND settled_amount = 0) OR (status <> 'active')"

_REJECT_LEDGER_MUTATION = """
CREATE FUNCTION docuflow_reject_credit_ledger_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Credit ledger entries cannot be modified';
END;
$$
"""

_LEDGER_APPEND_ONLY_TRIGGER = """
CREATE TRIGGER trg_credit_ledger_append_only
BEFORE UPDATE OR DELETE ON credit_ledger
FOR EACH ROW
EXECUTE FUNCTION docuflow_reject_credit_ledger_mutation()
"""

_BACKFILL_ACTIVE_RESERVATIONS = """
INSERT INTO credit_reservations (
    job_id, user_id, amount, status, settled_amount, created_at, updated_at
)
SELECT
    jobs.id,
    jobs.user_id,
    jobs.credits_reserved,
    'active',
    0,
    NOW(),
    NOW()
FROM jobs
WHERE jobs.credits_reserved > 0
  AND jobs.credits_settled = 0
  AND jobs.status IN ('queued', 'processing')
  AND EXISTS (
      SELECT 1
      FROM credit_ledger
      WHERE credit_ledger.idempotency_key = 'reserve:' || jobs.id
        AND credit_ledger.user_id = jobs.user_id
        AND credit_ledger.entry_type = 'reserve'
  )
  AND NOT EXISTS (
      SELECT 1 FROM credit_ledger
      WHERE credit_ledger.idempotency_key = 'settle:' || jobs.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM credit_ledger
      WHERE credit_ledger.idempotency_key = 'refund:' || jobs.id
  )
"""


def _ledger_user_fk_name() -> str:
    inspector = sa.inspect(op.get_bind())
    for foreign_key in inspector.get_foreign_keys("credit_ledger"):
        if foreign_key.get("constrained_columns") == ["user_id"] and foreign_key.get("referred_table") == "users":
            name = foreign_key.get("name")
            if isinstance(name, str) and name:
                return name
    raise RuntimeError("credit_ledger.user_id foreign key was not found.")


def upgrade() -> None:
    op.create_table(
        "credit_reservations",
        sa.Column("job_id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("settled_amount", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount >= 0", name="ck_credit_reservation_amount_nonnegative"),
        sa.CheckConstraint("settled_amount >= 0", name="ck_credit_reservation_settled_nonnegative"),
        sa.CheckConstraint("settled_amount <= amount", name="ck_credit_reservation_settled_within_hold"),
        sa.CheckConstraint(_RESERVATION_STATUS_SQL, name="ck_credit_reservation_status"),
        sa.CheckConstraint(_ACTIVE_UNSETTLED_SQL, name="ck_credit_reservation_active_unsettled"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_credit_reservations_user_id", "credit_reservations", ["user_id"])
    op.execute(sa.text(_BACKFILL_ACTIVE_RESERVATIONS))
    op.drop_constraint(_ledger_user_fk_name(), "credit_ledger", type_="foreignkey")
    op.create_foreign_key(
        _LEDGER_USER_FK,
        "credit_ledger",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(sa.text(_REJECT_LEDGER_MUTATION))
    op.execute(sa.text(_LEDGER_APPEND_ONLY_TRIGGER))


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_credit_ledger_append_only ON credit_ledger"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS docuflow_reject_credit_ledger_mutation()"))
    op.drop_constraint(_LEDGER_USER_FK, "credit_ledger", type_="foreignkey")
    op.create_foreign_key(
        "credit_ledger_user_id_fkey",
        "credit_ledger",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_index("ix_credit_reservations_user_id", table_name="credit_reservations")
    op.drop_table("credit_reservations")
