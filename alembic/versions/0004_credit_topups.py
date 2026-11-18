"""site settings and credit top-up orders

Revision ID: 0004_credit_topups
Revises: 0003_cost_efficient_reliability
Create Date: 2026-11-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_credit_topups"
down_revision: str | None = "0003_cost_efficient_reliability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "site_settings",
        sa.Column("key", sa.String(length=80), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.String(length=32), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "credit_topups",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("package_id", sa.String(length=40), nullable=False),
        sa.Column("package_name", sa.String(length=80), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("reference", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("payer_note", sa.String(length=500), nullable=True),
        sa.Column("paypal_order_id", sa.String(length=64), nullable=True),
        sa.Column("paypal_capture_id", sa.String(length=64), nullable=True),
        sa.Column("payment_snapshot", sa.JSON(), nullable=False),
        sa.Column("reviewed_by", sa.String(length=32), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_credit_topups_user_id", "credit_topups", ["user_id"])
    op.create_index("ix_credit_topups_method", "credit_topups", ["method"])
    op.create_index("ix_credit_topups_reference", "credit_topups", ["reference"], unique=True)
    op.create_index("ix_credit_topups_status", "credit_topups", ["status"])
    op.create_index("ix_credit_topups_paypal_order_id", "credit_topups", ["paypal_order_id"])


def downgrade() -> None:
    op.drop_index("ix_credit_topups_paypal_order_id", table_name="credit_topups")
    op.drop_index("ix_credit_topups_status", table_name="credit_topups")
    op.drop_index("ix_credit_topups_reference", table_name="credit_topups")
    op.drop_index("ix_credit_topups_method", table_name="credit_topups")
    op.drop_index("ix_credit_topups_user_id", table_name="credit_topups")
    op.drop_table("credit_topups")
    op.drop_table("site_settings")
