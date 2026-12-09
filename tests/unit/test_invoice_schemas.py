from __future__ import annotations

from decimal import Decimal

from docuflow.invoices import InvoiceData


def test_invoice_schema_keeps_missing_values_null_and_money_decimal() -> None:
    invoice = InvoiceData(
        document_id="document-1",
        total=Decimal("125000.50"),
        line_items=[{"description": "Service", "quantity": Decimal("2"), "unit_price": Decimal("62500.25")}],
    )

    assert invoice.total == Decimal("125000.50")
    assert invoice.vendor.name is None
    assert invoice.document_date is None
    assert invoice.line_items[0].amount is None
    assert invoice.validation.status == "not_checked"


def test_invoice_schema_preserves_receipt_and_unknown_document_types() -> None:
    receipt = InvoiceData(document_id="doc-2", document_type="receipt")
    unknown = InvoiceData(document_id="doc-3", document_type="unknown")

    assert receipt.document_type == "receipt"
    assert unknown.document_type == "unknown"


def test_invoice_schema_rejects_unmodeled_top_level_fields() -> None:
    try:
        InvoiceData(document_id="doc-4", unrecognized_secret="value")
    except ValueError:
        return
    raise AssertionError("Unexpected fields must be rejected")
