from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class InvoiceParty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    tax_id: str | None = None
    address: str | None = None


class InvoiceLineItemData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    sku: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    discount: Decimal | None = None
    tax: Decimal | None = None
    amount: Decimal | None = None
    source_page: int | None = Field(default=None, ge=1)


class InvoiceValidation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = "not_checked"
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list)


class InvoiceExtractionMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str | None = None
    model: str | None = None
    source_pages: list[int] = Field(default_factory=list)
    confidence_level: str | None = None


class InvoiceData(BaseModel):
    """Canonical, provider-neutral invoice/receipt payload.

    Missing values remain None; monetary and quantity values use Decimal.
    Human corrections are stored separately from the extraction snapshot.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1"
    id: str | None = None
    batch_id: str | None = None
    document_id: str
    document_type: str = "unknown"
    source_type: str = "unknown"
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
    payment: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    extraction: InvoiceExtractionMetadata = Field(default_factory=InvoiceExtractionMetadata)
    validation: InvoiceValidation = Field(default_factory=InvoiceValidation)
    review_status: str = "pending"
    created_at: datetime | None = None
    updated_at: datetime | None = None
