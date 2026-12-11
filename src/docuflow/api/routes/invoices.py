from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docuflow.api.deps import get_db, require_csrf, require_user
from docuflow.api.schemas import (
    InvoiceAcceptRequest,
    InvoiceCorrectionRequest,
    InvoiceLineItemOut,
    InvoiceOut,
    InvoiceReviewOut,
    InvoiceReviewPage,
)
from docuflow.exceptions import NotFoundError
from docuflow.models import InvoiceLineItem, InvoiceRecord, InvoiceReview, User
from docuflow.services.invoice_review import InvoiceReviewService

router = APIRouter(prefix="/v1/invoices", tags=["invoices"])


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _line_out(line: InvoiceLineItem) -> InvoiceLineItemOut:
    return InvoiceLineItemOut(
        id=line.id,
        position=line.position,
        description=line.description,
        sku=line.sku,
        quantity=_decimal(line.quantity),
        unit=line.unit,
        unit_price=_decimal(line.unit_price),
        discount=_decimal(line.discount),
        tax=_decimal(line.tax),
        amount=_decimal(line.amount),
        source_page=line.source_page,
    )


def _invoice_out(db: Session, invoice: InvoiceRecord) -> InvoiceOut:
    lines = db.scalars(
        select(InvoiceLineItem)
        .where(InvoiceLineItem.invoice_id == invoice.id)
        .order_by(InvoiceLineItem.position)
    )
    return InvoiceOut(
        id=invoice.id,
        batch_id=invoice.batch_id,
        document_id=invoice.document_id,
        schema_version=invoice.schema_version,
        document_type=invoice.document_type,
        source_type=invoice.source_type,
        document_number=invoice.document_number,
        vendor_name=invoice.vendor_name,
        vendor_tax_id=invoice.vendor_tax_id,
        vendor_address=invoice.vendor_address,
        customer_name=invoice.customer_name,
        customer_tax_id=invoice.customer_tax_id,
        customer_address=invoice.customer_address,
        document_date=invoice.document_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        subtotal=_decimal(invoice.subtotal),
        discount=_decimal(invoice.discount),
        tax=_decimal(invoice.tax),
        shipping=_decimal(invoice.shipping),
        total=_decimal(invoice.total),
        amount_paid=_decimal(invoice.amount_paid),
        balance_due=_decimal(invoice.balance_due),
        payment=invoice.payment or {},
        notes=invoice.notes,
        validation_status=invoice.validation_status,
        validation_warnings=invoice.validation_warnings or [],
        validation_errors=invoice.validation_errors or [],
        review_status=invoice.review_status,
        version=invoice.version,
        line_items=[_line_out(line) for line in lines],
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


def _owned_invoice(db: Session, user: User, invoice_id: str) -> InvoiceRecord:
    invoice = db.scalar(
        select(InvoiceRecord).where(
            InvoiceRecord.id == invoice_id,
            InvoiceRecord.user_id == user.id,
        )
    )
    if invoice is None:
        raise NotFoundError("Invoice not found.")
    return invoice


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(
    invoice_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return _invoice_out(db, _owned_invoice(db, user, invoice_id))


@router.get("/{invoice_id}/reviews", response_model=InvoiceReviewPage)
def list_invoice_reviews(
    invoice_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> InvoiceReviewPage:
    _owned_invoice(db, user, invoice_id)
    base = select(InvoiceReview).where(InvoiceReview.invoice_id == invoice_id)
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = db.scalars(
        base.order_by(InvoiceReview.version.desc(), InvoiceReview.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return InvoiceReviewPage(
        items=[
            InvoiceReviewOut(
                id=row.id,
                action=row.action,
                changes=row.changes or {},
                note=row.note,
                version=row.version,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/{invoice_id}/accept", response_model=InvoiceOut)
def accept_invoice(
    invoice_id: str,
    payload: InvoiceAcceptRequest,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    invoice = InvoiceReviewService(db).accept(
        user,
        invoice_id=invoice_id,
        expected_version=payload.expected_version,
        note=payload.note,
    )
    return _invoice_out(db, invoice)


@router.post("/{invoice_id}/correct", response_model=InvoiceOut)
def correct_invoice(
    invoice_id: str,
    payload: InvoiceCorrectionRequest,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    invoice = InvoiceReviewService(db).correct(
        user,
        invoice_id=invoice_id,
        expected_version=payload.expected_version,
        changes=payload.changes,
        note=payload.note,
    )
    return _invoice_out(db, invoice)
