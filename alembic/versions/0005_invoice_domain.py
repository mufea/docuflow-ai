"""invoice and receipt domain persistence

Revision ID: 0005_invoice_domain
Revises: 0004_credit_topups
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_invoice_domain"
down_revision: str | None = "0004_credit_topups"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invoice_batches",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("total_documents", sa.Integer(), nullable=False),
        sa.Column("processed_documents", sa.Integer(), nullable=False),
        sa.Column("failed_documents", sa.Integer(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_invoice_batch_user_idempotency"),
        sa.CheckConstraint(
            "total_documents >= 0 AND processed_documents >= 0 AND failed_documents >= 0 "
            "AND processed_documents + failed_documents <= total_documents",
            name="ck_invoice_batch_document_counts",
        ),
    )
    op.create_index("ix_invoice_batches_user_id", "invoice_batches", ["user_id"])
    op.create_index("ix_invoice_batches_status", "invoice_batches", ["status"])

    op.create_table(
        "invoice_records",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", sa.String(length=32), sa.ForeignKey("invoice_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_id", sa.String(length=32), sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("schema_version", sa.String(length=24), nullable=False),
        sa.Column("document_type", sa.String(length=24), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("document_number", sa.String(length=120), nullable=True),
        sa.Column("vendor_name", sa.String(length=255), nullable=True),
        sa.Column("vendor_tax_id", sa.String(length=80), nullable=True),
        sa.Column("vendor_address", sa.Text(), nullable=True),
        sa.Column("customer_name", sa.String(length=255), nullable=True),
        sa.Column("customer_tax_id", sa.String(length=80), nullable=True),
        sa.Column("customer_address", sa.Text(), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column("subtotal", sa.Numeric(20, 6), nullable=True),
        sa.Column("discount", sa.Numeric(20, 6), nullable=True),
        sa.Column("tax", sa.Numeric(20, 6), nullable=True),
        sa.Column("shipping", sa.Numeric(20, 6), nullable=True),
        sa.Column("total", sa.Numeric(20, 6), nullable=True),
        sa.Column("amount_paid", sa.Numeric(20, 6), nullable=True),
        sa.Column("balance_due", sa.Numeric(20, 6), nullable=True),
        sa.Column("payment", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("extraction_provider", sa.String(length=80), nullable=True),
        sa.Column("extraction_model", sa.String(length=120), nullable=True),
        sa.Column("source_pages", sa.JSON(), nullable=False),
        sa.Column("confidence_level", sa.String(length=24), nullable=True),
        sa.Column("validation_status", sa.String(length=24), nullable=False),
        sa.Column("validation_warnings", sa.JSON(), nullable=False),
        sa.Column("validation_errors", sa.JSON(), nullable=False),
        sa.Column("extraction_snapshot", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("batch_id", "document_id", name="uq_invoice_batch_document"),
        sa.CheckConstraint("version >= 1", name="ck_invoice_record_version_positive"),
    )
    op.create_index("ix_invoice_records_user_id", "invoice_records", ["user_id"])
    op.create_index("ix_invoice_records_batch_id", "invoice_records", ["batch_id"])
    op.create_index("ix_invoice_records_document_id", "invoice_records", ["document_id"])
    op.create_index("ix_invoice_records_document_type", "invoice_records", ["document_type"])
    op.create_index("ix_invoice_records_document_number", "invoice_records", ["document_number"])
    op.create_index("ix_invoice_records_validation_status", "invoice_records", ["validation_status"])
    op.create_index("ix_invoice_records_review_status", "invoice_records", ["review_status"])

    op.create_table(
        "invoice_line_items",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("invoice_id", sa.String(length=32), sa.ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("sku", sa.String(length=120), nullable=True),
        sa.Column("quantity", sa.Numeric(20, 6), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column("unit_price", sa.Numeric(20, 6), nullable=True),
        sa.Column("discount", sa.Numeric(20, 6), nullable=True),
        sa.Column("tax", sa.Numeric(20, 6), nullable=True),
        sa.Column("amount", sa.Numeric(20, 6), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("invoice_id", "position", name="uq_invoice_line_item_position"),
        sa.CheckConstraint("position >= 0", name="ck_invoice_line_item_position_nonnegative"),
    )
    op.create_index("ix_invoice_line_items_invoice_id", "invoice_line_items", ["invoice_id"])

    op.create_table(
        "invoice_reviews",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("invoice_id", sa.String(length=32), sa.ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_invoice_review_version_positive"),
    )
    op.create_index("ix_invoice_reviews_invoice_id", "invoice_reviews", ["invoice_id"])
    op.create_index("ix_invoice_reviews_user_id", "invoice_reviews", ["user_id"])
    op.create_index("ix_invoice_reviews_reviewer_user_id", "invoice_reviews", ["reviewer_user_id"])


def downgrade() -> None:
    op.drop_index("ix_invoice_reviews_reviewer_user_id", table_name="invoice_reviews")
    op.drop_index("ix_invoice_reviews_user_id", table_name="invoice_reviews")
    op.drop_index("ix_invoice_reviews_invoice_id", table_name="invoice_reviews")
    op.drop_table("invoice_reviews")
    op.drop_index("ix_invoice_line_items_invoice_id", table_name="invoice_line_items")
    op.drop_table("invoice_line_items")
    op.drop_index("ix_invoice_records_review_status", table_name="invoice_records")
    op.drop_index("ix_invoice_records_validation_status", table_name="invoice_records")
    op.drop_index("ix_invoice_records_document_number", table_name="invoice_records")
    op.drop_index("ix_invoice_records_document_type", table_name="invoice_records")
    op.drop_index("ix_invoice_records_document_id", table_name="invoice_records")
    op.drop_index("ix_invoice_records_batch_id", table_name="invoice_records")
    op.drop_index("ix_invoice_records_user_id", table_name="invoice_records")
    op.drop_table("invoice_records")
    op.drop_index("ix_invoice_batches_status", table_name="invoice_batches")
    op.drop_index("ix_invoice_batches_user_id", table_name="invoice_batches")
    op.drop_table("invoice_batches")
