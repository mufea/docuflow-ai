from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError as PydanticValidationError

from docuflow.invoices.financial import (
    CURRENCY_EXPONENTS,
    currency_tolerance,
    duplicate_fingerprint,
    validate_invoice_financials,
)
from docuflow.invoices.schemas import InvoiceData, InvoiceExtractionCandidate, InvoiceValidation


def _candidate(**overrides) -> InvoiceExtractionCandidate:
    values = {
        "document_type": "invoice",
        "currency": "USD",
        "tax_treatment": "exclusive",
        "subtotal": "100.00",
        "discount": "0.00",
        "tax": "10.00",
        "shipping": "0.00",
        "total": "110.00",
        "amount_paid": "100.00",
        "balance_due": "10.00",
    }
    values.update(overrides)
    return InvoiceExtractionCandidate.model_validate(values)


def _invoice(candidate: InvoiceExtractionCandidate) -> InvoiceData:
    values = candidate.model_dump()
    values.pop("tax_treatment", None)
    values.update({"document_id": "doc-1", "source_type": "digital_pdf"})
    return InvoiceData.model_validate(values)


@pytest.mark.parametrize(
    ("currency", "expected"),
    [
        ("IDR", Decimal("1")),
        ("JPY", Decimal("1")),
        ("KRW", Decimal("1")),
        ("VND", Decimal("1")),
        ("CLP", Decimal("1")),
        ("USD", Decimal("0.01")),
        ("GBP", Decimal("0.01")),
        ("EUR", Decimal("0.01")),
    ],
)
def test_supported_currency_tolerances(currency: str, expected: Decimal) -> None:
    assert currency_tolerance(currency) == expected
    assert currency in CURRENCY_EXPONENTS


@pytest.mark.parametrize("currency", [None, "CAD", "XXX", " usd "])
def test_unknown_currency_has_no_implicit_tolerance(currency: str | None) -> None:
    if currency == " usd ":
        assert currency_tolerance(currency) == Decimal("0.01")
    else:
        assert currency_tolerance(currency) is None


def test_exact_exclusive_invoice_is_valid() -> None:
    candidate = _candidate()
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "valid"
    assert result.errors == []
    assert result.warnings == []


def test_tax_treatment_unknown_is_not_checked_not_invalid() -> None:
    candidate = _candidate(tax_treatment="unknown")
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "not_checked"
    assert result.errors == []


def test_tax_inclusive_formula_does_not_add_tax_twice() -> None:
    candidate = _candidate(
        tax_treatment="inclusive",
        subtotal="110.00",
        tax="10.00",
        total="110.00",
    )
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "warning"
    assert any(item.code == "tax_inclusive_total" for item in result.warnings)


def test_rounding_difference_within_currency_tolerance_is_warning() -> None:
    candidate = _candidate(total="110.01")
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "warning"
    assert any(item.code == "rounding_within_tolerance" for item in result.warnings)
    assert result.errors == []


def test_unknown_currency_marks_formula_not_checked() -> None:
    candidate = _candidate(currency="CAD")
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "warning"
    assert any(item.code == "currency_precision_unknown" for item in result.warnings)
    assert result.errors == []


def test_missing_total_is_invalid_for_known_document_type() -> None:
    candidate = _candidate(total=None)
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "invalid"
    assert any(item.code == "missing_total" for item in result.errors)


def test_credit_note_can_have_negative_total() -> None:
    candidate = _candidate(
        document_type="credit_note",
        subtotal="-100.00",
        tax="-10.00",
        total="-110.00",
        amount_paid="0.00",
        balance_due="-110.00",
    )
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert not any(item.code == "negative_total_non_credit_note" for item in result.warnings)


def test_float_money_is_rejected_at_top_level_and_nested() -> None:
    with pytest.raises(PydanticValidationError):
        InvoiceExtractionCandidate.model_validate({"subtotal": 1.25})
    with pytest.raises(PydanticValidationError):
        InvoiceExtractionCandidate.model_validate(
            {"line_items": [{"description": "Item", "unit_price": 1.25}]}
        )


def test_open_payment_and_finding_dictionaries_are_rejected() -> None:
    with pytest.raises(PydanticValidationError):
        InvoiceData.model_validate(
            {"document_id": "doc-1", "payment": {"unapproved_key": "value"}}
        )
    with pytest.raises(PydanticValidationError):
        InvoiceValidation.model_validate(
            {"warnings": [{"code": "x", "message": "y", "unexpected": "value"}]}
        )


def test_duplicate_fingerprint_requires_all_fields_and_is_user_scoped() -> None:
    args = {
        "vendor_name": "Example Vendor",
        "document_number": "INV-1",
        "document_date": date(2026, 12, 10),
        "currency": "USD",
        "total": Decimal("12.50"),
    }
    first = duplicate_fingerprint(user_id="user-a", **args)
    second = duplicate_fingerprint(user_id="user-b", **args)
    assert first is not None
    assert second is not None
    assert first != second
    assert duplicate_fingerprint(user_id="user-a", **{**args, "document_number": None}) is None



def test_exclusive_total_mismatch_is_invalid() -> None:
    candidate = _candidate(total="125.00")
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert result.status == "invalid"
    assert any(item.code == "total_mismatch" for item in result.errors)


def test_line_item_amount_is_checked_deterministically() -> None:
    candidate = _candidate(
        line_items=[
            {
                "description": "Widget",
                "quantity": "2",
                "unit_price": "5.00",
                "discount": "0.00",
                "tax": "1.00",
                "amount": "11.00",
            }
        ]
    )
    result = validate_invoice_financials(candidate, _invoice(candidate))
    assert not any(item.code == "line_amount_mismatch" for item in result.errors)


def test_line_item_float_is_rejected_even_when_nested() -> None:
    with pytest.raises(PydanticValidationError):
        InvoiceExtractionCandidate.model_validate(
            {
                "line_items": [
                    {
                        "description": "Widget",
                        "quantity": "2",
                        "unit_price": "5.00",
                        "discount": "0.00",
                        "tax": "1.00",
                        "amount": 11.0,
                    }
                ]
            }
        )


def test_decimal_precision_is_limited_to_six_places() -> None:
    with pytest.raises(PydanticValidationError):
        InvoiceExtractionCandidate.model_validate({"subtotal": "0.0000001"})
