from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentType = Literal["invoice", "receipt", "credit_note", "unknown"]
SourceType = Literal["image", "digital_pdf", "scanned_pdf", "mixed_pdf", "unknown"]
ValidationStatus = Literal["valid", "warning", "invalid", "not_checked"]
TaxTreatment = Literal["exclusive", "inclusive", "unknown"]


class StrictInvoiceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_float_decimals(cls, value: object, info):
        field = cls.model_fields.get(info.field_name)
        annotation = field.annotation if field is not None else None
        if annotation is Decimal or Decimal in get_args(annotation):
            if isinstance(value, float) or isinstance(value, bool):
                raise ValueError("Decimal values must not be supplied as floating-point numbers.")
            if value is not None:
                try:
                    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
                except (InvalidOperation, ValueError):
                    return value
                if cast(int, decimal_value.as_tuple().exponent) < -6:
                    raise ValueError("Decimal values may contain at most 6 decimal places.")
        return value


class InvoiceParty(StrictInvoiceModel):
    name: str | None = None
    tax_id: str | None = None
    address: str | None = None


class InvoicePayment(StrictInvoiceModel):
    method: str | None = None
    reference: str | None = None
    paid_at: datetime | None = None
    terms: str | None = None


class InvoiceLineItemData(StrictInvoiceModel):
    description: str | None = None
    sku: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    discount: Decimal | None = None
    tax: Decimal | None = None
    amount: Decimal | None = None
    source_page: int | None = Field(default=None, ge=1)


class InvoiceFinding(StrictInvoiceModel):
    code: str
    message: str
    field: str | None = None
    source_pages: list[int] = Field(default_factory=list)


class InvoiceValidation(StrictInvoiceModel):
    status: ValidationStatus = "not_checked"
    warnings: list[InvoiceFinding] = Field(default_factory=list)
    errors: list[InvoiceFinding] = Field(default_factory=list)


class InvoiceExtractionMetadata(StrictInvoiceModel):
    provider: str | None = None
    model: str | None = None
    source_pages: list[int] = Field(default_factory=list)
    confidence_level: str | None = None


class InvoiceData(StrictInvoiceModel):
    """Canonical, provider-neutral invoice/receipt payload, schema version 1."""

    schema_version: Literal["1"] = "1"
    id: str | None = None
    batch_id: str | None = None
    document_id: str
    document_type: DocumentType = "unknown"
    source_type: SourceType = "unknown"
    document_number: str | None = None
    vendor: InvoiceParty = Field(default_factory=InvoiceParty)
    customer: InvoiceParty = Field(default_factory=InvoiceParty)
    document_date: date | None = None
    due_date: date | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    discount: Decimal | None = None
    tax: Decimal | None = None
    shipping: Decimal | None = None
    total: Decimal | None = None
    amount_paid: Decimal | None = None
    balance_due: Decimal | None = None
    line_items: list[InvoiceLineItemData] = Field(default_factory=list)
    payment: InvoicePayment = Field(default_factory=InvoicePayment)
    notes: str | None = None
    extraction: InvoiceExtractionMetadata = Field(default_factory=InvoiceExtractionMetadata)
    validation: InvoiceValidation = Field(default_factory=InvoiceValidation)
    review_status: Literal["pending", "reviewed", "corrected"] = "pending"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class InvoiceExtractionCandidate(StrictInvoiceModel):
    """Closed AI extraction contract; tax_treatment is transient and not persisted."""

    document_type: DocumentType = "unknown"
    document_number: str | None = None
    vendor: InvoiceParty = Field(default_factory=InvoiceParty)
    customer: InvoiceParty = Field(default_factory=InvoiceParty)
    document_date: date | None = None
    due_date: date | None = None
    currency: str | None = None
    tax_treatment: TaxTreatment | None = None
    subtotal: Decimal | None = None
    discount: Decimal | None = None
    tax: Decimal | None = None
    shipping: Decimal | None = None
    total: Decimal | None = None
    amount_paid: Decimal | None = None
    balance_due: Decimal | None = None
    line_items: list[InvoiceLineItemData] = Field(default_factory=list)
    payment: InvoicePayment = Field(default_factory=InvoicePayment)
    notes: str | None = None
