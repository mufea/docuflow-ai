from __future__ import annotations

from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, UniqueConstraint

from docuflow.models import InvoiceBatch, InvoiceLineItem, InvoiceRecord, InvoiceReview


def _constraints(model: type) -> tuple[set[tuple[str, ...]], set[str]]:
    table = model.__table__
    unique = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    checks = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint) and constraint.name is not None
    }
    return unique, checks


def test_invoice_models_are_registered_with_expected_tables() -> None:
    assert InvoiceBatch.__tablename__ == "invoice_batches"
    assert InvoiceRecord.__tablename__ == "invoice_records"
    assert InvoiceLineItem.__tablename__ == "invoice_line_items"
    assert InvoiceReview.__tablename__ == "invoice_reviews"


def test_invoice_batch_idempotency_and_count_constraints() -> None:
    unique, checks = _constraints(InvoiceBatch)
    assert ("user_id", "idempotency_key") in unique
    assert "ck_invoice_batch_document_counts" in checks


def test_invoice_record_preserves_decimal_precision_and_extraction_snapshot() -> None:
    table = InvoiceRecord.__table__
    total_type = table.c.total.type
    assert isinstance(total_type, Numeric)
    assert (total_type.precision, total_type.scale) == (20, 6)
    assert table.c.total.nullable is True
    assert table.c.extraction_snapshot.nullable is False
    assert table.c.source_pages.nullable is False


def test_invoice_line_items_have_stable_positions_and_decimal_values() -> None:
    unique, checks = _constraints(InvoiceLineItem)
    assert ("invoice_id", "position") in unique
    assert "ck_invoice_line_item_position_nonnegative" in checks
    amount_type = InvoiceLineItem.__table__.c.amount.type
    assert isinstance(amount_type, Numeric)
    assert (amount_type.precision, amount_type.scale) == (20, 6)


def test_invoice_review_history_is_append_oriented() -> None:
    table = InvoiceReview.__table__
    assert table.c.changes.nullable is False
    assert table.c.version.nullable is False
    assert table.c.reviewer_user_id.foreign_keys.pop().ondelete == "SET NULL"
