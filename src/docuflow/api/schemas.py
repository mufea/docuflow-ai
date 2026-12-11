from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class RegisterRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    name: str = Field(min_length=2, max_length=120)
    cf_turnstile_response: str | None = Field(default=None, alias="cf-turnstile-response")


class LoginRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    email: EmailStr
    password: str
    cf_turnstile_response: str | None = Field(default=None, alias="cf-turnstile-response")


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    password: str = Field(min_length=10, max_length=200)


class TokenRequest(BaseModel):
    token: str


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)


class AdminUserUpdate(BaseModel):
    """Fields an administrator may change. Role, plan, credits, and secrets are rejected."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None

    @model_validator(mode="after")
    def require_a_change(self) -> AdminUserUpdate:
        if self.name is None and self.email is None:
            raise ValueError("Provide a name or email to update.")
        if self.name is not None and len(self.name.strip()) < 2:
            raise ValueError("Name must be between 2 and 120 characters.")
        return self


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    plan_slug: str
    email_verified: bool
    credits_available: int
    credits_balance: int
    credits_reserved: int


class DocumentOut(BaseModel):
    id: str
    original_filename: str
    content_type: str
    kind: str
    byte_size: int
    page_count: int | None
    origin: str
    expires_at: datetime
    created_at: datetime | None = None


class JobCreateRequest(BaseModel):
    operation: str
    document_ids: list[str]
    params: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None


class JobOut(BaseModel):
    id: str
    operation: str
    status: str
    progress: int
    params: dict[str, Any]
    input_document_ids: list[str]
    result_document_ids: list[str]
    result_payload: dict[str, Any]
    error_code: str | None
    error_message: str | None
    credits_reserved: int
    created_at: datetime | None = None
    completed_at: datetime | None = None


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int


class PlanOut(BaseModel):
    slug: str
    name: str
    monthly_credits: int
    max_file_bytes: int
    max_pages: int
    max_ai_requests_per_day: int
    features: dict[str, Any]


class LedgerOut(BaseModel):
    id: str
    amount: int
    entry_type: str
    description: str
    job_id: str | None
    created_at: datetime | None = None


class LedgerPage(BaseModel):
    items: list[LedgerOut]
    total: int
    page: int
    page_size: int


class TopupCreateRequest(BaseModel):
    package_id: str = Field(min_length=2, max_length=40)
    method: str = Field(min_length=3, max_length=32)


class TopupNoteRequest(BaseModel):
    payer_note: str = Field(default="", max_length=500)


class TopupCaptureRequest(BaseModel):
    paypal_order_id: str | None = Field(default=None, max_length=64)


class TopupReviewRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class PaymentSettingsUpdate(BaseModel):
    bank_name: str = Field(default="", max_length=120)
    account_name: str = Field(default="", max_length=120)
    account_number: str = Field(default="", max_length=64)
    branch: str = Field(default="", max_length=120)
    instructions: str = Field(default="", max_length=2000)
    paypal_email: str = Field(default="", max_length=320)
    paypal_me_link: str = Field(default="", max_length=300)
    packages: list[dict[str, Any]]


class InvoiceAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expected_version: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=2000)


class InvoiceCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expected_version: int = Field(ge=1)
    changes: dict[str, Any]
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("changes")
    @classmethod
    def require_changes(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("Provide at least one invoice field to correct.")
        return value


class InvoiceLineItemOut(BaseModel):
    id: str
    position: int
    description: str
    sku: str | None
    quantity: str | None
    unit: str | None
    unit_price: str | None
    discount: str | None
    tax: str | None
    amount: str | None
    source_page: int | None


class InvoiceOut(BaseModel):
    id: str
    batch_id: str
    document_id: str
    schema_version: str
    document_type: str
    source_type: str
    document_number: str | None
    vendor_name: str | None
    vendor_tax_id: str | None
    vendor_address: str | None
    customer_name: str | None
    customer_tax_id: str | None
    customer_address: str | None
    document_date: date | None
    due_date: date | None
    currency: str | None
    subtotal: str | None
    discount: str | None
    tax: str | None
    shipping: str | None
    total: str | None
    amount_paid: str | None
    balance_due: str | None
    payment: dict[str, Any]
    notes: str | None
    validation_status: str
    validation_warnings: list[dict[str, Any]]
    validation_errors: list[dict[str, Any]]
    review_status: str
    version: int
    line_items: list[InvoiceLineItemOut]
    created_at: datetime | None
    updated_at: datetime | None


class InvoiceReviewOut(BaseModel):
    id: str
    action: str
    changes: dict[str, Any]
    note: str | None
    version: int
    created_at: datetime


class InvoiceReviewPage(BaseModel):
    items: list[InvoiceReviewOut]
    total: int
    page: int
    page_size: int
