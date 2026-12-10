from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from docuflow.invoices.schemas import InvoiceData, InvoiceFinding, InvoiceValidation, ValidationStatus

if TYPE_CHECKING:
    from docuflow.invoices.schemas import InvoiceExtractionCandidate

# Explicitly supported by PR-3. Unlisted currencies are deliberately not guessed.
CURRENCY_EXPONENTS: dict[str, int] = {
    "IDR": 0,
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
    "CLP": 0,
    "USD": 2,
    "GBP": 2,
    "EUR": 2,
}


def currency_tolerance(currency: str | None) -> Decimal | None:
    if currency is None:
        return None
    exponent = CURRENCY_EXPONENTS.get(currency.strip().upper())
    if exponent is None:
        return None
    return Decimal(1).scaleb(-exponent)


def _finding(code: str, message: str, field: str | None = None) -> InvoiceFinding:
    return InvoiceFinding(code=code, message=message, field=field)


def validate_invoice_financials(
    candidate: InvoiceExtractionCandidate,
    invoice: InvoiceData,
) -> InvoiceValidation:
    warnings: list[InvoiceFinding] = []
    errors: list[InvoiceFinding] = []
    checked = 0
    not_checked = 0

    tolerance = currency_tolerance(candidate.currency)
    if candidate.currency is None or tolerance is None:
        warnings.append(
            _finding(
                "currency_precision_unknown",
                "Currency precision is not defined by the PR-3 supported currency table.",
                "currency",
            )
        )

    if candidate.document_type in {"invoice", "receipt", "credit_note"} and candidate.total is None:
        errors.append(_finding("missing_total", "A total is required for this document type.", "total"))

    if candidate.due_date and candidate.document_date and candidate.due_date < candidate.document_date:
        warnings.append(
            _finding(
                "due_date_before_document_date",
                "Due date is earlier than document date.",
                "due_date",
            )
        )

    if candidate.total is not None and candidate.total < 0 and candidate.document_type != "credit_note":
        warnings.append(
            _finding("negative_total_non_credit_note", "Negative total on a non-credit-note document.", "total")
        )

    if candidate.tax_treatment == "inclusive":
        warnings.append(
            _finding(
                "tax_inclusive_total",
                "Tax-inclusive treatment is retained; tax is not added twice.",
                "tax",
            )
        )

    if tolerance is None:
        not_checked += 1
    elif candidate.subtotal is None or candidate.shipping is None or candidate.discount is None:
        not_checked += 1
    elif candidate.tax_treatment not in {"exclusive", "inclusive"}:
        not_checked += 1
    elif candidate.total is None:
        not_checked += 1
    elif candidate.tax_treatment == "exclusive":
        if candidate.tax is None:
            not_checked += 1
        else:
            expected = candidate.subtotal + candidate.tax + candidate.shipping - candidate.discount
            checked += 1
            if abs(expected - candidate.total) > tolerance:
                errors.append(
                    _finding(
                        "total_mismatch",
                        "Header total differs from the exclusive-tax calculation.",
                        "total",
                    )
                )
            elif expected != candidate.total:
                warnings.append(
                    _finding("rounding_within_tolerance", "Header difference is within currency tolerance.", "total")
                )
    else:
        expected = candidate.subtotal + candidate.shipping - candidate.discount
        checked += 1
        if abs(expected - candidate.total) > tolerance:
            errors.append(
                _finding(
                    "total_mismatch",
                    "Header total differs from the inclusive-tax calculation.",
                    "total",
                )
            )
        elif expected != candidate.total:
            warnings.append(
                _finding("rounding_within_tolerance", "Header difference is within currency tolerance.", "total")
            )

    for index, item in enumerate(candidate.line_items):
        if item.quantity is None or item.unit_price is None or item.discount is None or item.amount is None:
            not_checked += 1
            continue
        if tolerance is None or candidate.tax_treatment not in {"exclusive", "inclusive"}:
            not_checked += 1
            continue
        expected_line = item.quantity * item.unit_price - item.discount
        if candidate.tax_treatment == "exclusive":
            if item.tax is None:
                not_checked += 1
                continue
            expected_line += item.tax
        checked += 1
        if abs(expected_line - item.amount) > tolerance:
            errors.append(
                _finding(
                    "line_amount_mismatch",
                    f"Line item {index + 1} differs from its deterministic calculation.",
                    f"line_items[{index}].amount",
                )
            )
        elif expected_line != item.amount:
            warnings.append(
                _finding(
                    "line_rounding_within_tolerance",
                    f"Line item {index + 1} differs only within currency tolerance.",
                    f"line_items[{index}].amount",
                )
            )

    if candidate.amount_paid is None or candidate.balance_due is None or candidate.total is None:
        not_checked += 1
    elif tolerance is None:
        not_checked += 1
    else:
        expected_balance = candidate.amount_paid + candidate.balance_due
        checked += 1
        if abs(expected_balance - candidate.total) > tolerance:
            errors.append(
                _finding("payment_balance_mismatch", "Paid amount plus balance due differs from total.", "balance_due")
            )
        elif expected_balance != candidate.total:
            warnings.append(
                _finding(
                    "payment_rounding_within_tolerance",
                    "Payment balance differs only within currency tolerance.",
                    "balance_due",
                )
            )

    status: ValidationStatus
    if errors:
        status = "invalid"
    elif warnings:
        status = "warning"
    elif not_checked:
        status = "not_checked"
    elif checked:
        status = "valid"
    else:
        status = "not_checked"

    return InvoiceValidation(status=status, warnings=warnings, errors=errors)


def duplicate_fingerprint(
    *,
    user_id: str,
    vendor_name: str | None,
    document_number: str | None,
    document_date: date | None,
    currency: str | None,
    total: Decimal | None,
) -> str | None:
    values = (vendor_name, document_number, document_date, currency, total)
    if any(value is None or (isinstance(value, str) and not value.strip()) for value in values):
        return None
    payload = {
        "user_id": user_id,
        "vendor": " ".join((vendor_name or "").casefold().split()),
        "document_number": (document_number or "").strip().casefold(),
        "document_date": document_date.isoformat() if document_date else None,
        "currency": (currency or "").strip().upper(),
        "total": format(total, "f") if total is not None else None,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
