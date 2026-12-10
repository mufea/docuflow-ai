"""Internal invoice review. No public API, job wiring, or credit charges."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.invoices.financial import duplicate_fingerprint, validate_invoice_financials
from docuflow.invoices.schemas import (
    InvoiceData,
    InvoiceExtractionCandidate,
    InvoiceFinding,
    InvoiceLineItemData,
    InvoiceValidation,
)
from docuflow.models import InvoiceLineItem, InvoiceRecord, InvoiceReview, User
from docuflow.services.invoices import InvoicePersistenceService

_HEADER_FIELDS = (
    "document_type",
    "source_type",
    "document_number",
    "vendor_name",
    "vendor_tax_id",
    "vendor_address",
    "customer_name",
    "customer_tax_id",
    "customer_address",
    "document_date",
    "due_date",
    "currency",
    "subtotal",
    "discount",
    "tax",
    "shipping",
    "total",
    "amount_paid",
    "balance_due",
    "payment",
    "notes",
)
_FORBIDDEN_FIELDS = frozenset(
    {
        "id",
        "user_id",
        "reviewer_user_id",
        "batch_id",
        "document_id",
        "schema_version",
        "extraction",
        "extraction_snapshot",
        "extraction_provider",
        "extraction_model",
        "source_pages",
        "confidence_level",
        "fingerprint",
        "version",
        "review_status",
        "validation",
        "validation_status",
        "validation_warnings",
        "validation_errors",
        "created_at",
        "updated_at",
        "note",
    }
)
_ALLOWED_FIELDS = frozenset((*_HEADER_FIELDS, "line_items"))
_VENDOR_FIELDS = {"vendor_name": "name", "vendor_tax_id": "tax_id", "vendor_address": "address"}
_CUSTOMER_FIELDS = {"customer_name": "name", "customer_tax_id": "tax_id", "customer_address": "address"}
_TAX_TREATMENTS = {None, "exclusive", "inclusive", "unknown"}


class InvoiceReviewService:
    """Approve or correct a persisted invoice for its owning user.

    The owner is the authenticated user supplied by the caller. A different user, including
    an administrator, is told the invoice does not exist. Corrections compare ``version`` in
    the same UPDATE that writes the new values. The extraction snapshot is never assigned.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def accept(
        self,
        owner: User,
        *,
        invoice_id: str,
        expected_version: int,
        note: str | None = None,
    ) -> InvoiceRecord:
        self._require_version(expected_version)
        note = self._require_note(note)
        record = self._owned_invoice(owner, invoice_id)
        if record.review_status == "reviewed":
            return record
        if record.review_status != "pending":
            raise ConflictError("This invoice can no longer be approved.")
        if record.version != expected_version:
            raise ConflictError("Invoice version is stale.")
        try:
            claimed = self._claim(record, owner, expected_version, {"review_status": "reviewed"})
            if claimed != 1:
                self.session.rollback()
                current = self._owned_invoice(owner, invoice_id)
                if current.review_status == "reviewed":
                    return current
                raise ConflictError("Invoice version is stale.")
            self.session.add(
                self._history(record, owner, action="accept", changes={}, note=note, version=expected_version + 1)
            )
            self.session.commit()
        except ConflictError:
            raise
        except Exception:
            self.session.rollback()
            raise
        self.session.refresh(record)
        return record

    def correct(
        self,
        owner: User,
        *,
        invoice_id: str,
        expected_version: int,
        changes: dict[str, Any],
        note: str | None = None,
    ) -> InvoiceRecord:
        self._require_version(expected_version)
        note = self._require_note(note)
        record = self._owned_invoice(owner, invoice_id)
        if record.review_status not in {"pending", "reviewed", "corrected"}:
            raise ConflictError("This invoice cannot be corrected.")
        if record.version != expected_version:
            raise ConflictError("Invoice version is stale.")
        lines = self._lines(record.id)
        baseline, _ = self._apply_changes(record, lines, {})
        invoice, replace_lines = self._apply_changes(record, lines, changes)
        validation = self._revalidate(owner, record, invoice)
        history_changes = self._history_changes(baseline, invoice, changes, replace_lines)
        values = self._corrected_values(invoice, validation)
        try:
            claimed = self._claim(record, owner, expected_version, values)
            if claimed != 1:
                self.session.rollback()
                raise ConflictError("Invoice version is stale.")
            if replace_lines is not None:
                self.session.execute(delete(InvoiceLineItem).where(InvoiceLineItem.invoice_id == record.id))
                for position, line in enumerate(replace_lines):
                    self.session.add(self._line(record.id, position, line))
            self.session.add(
                self._history(
                    record,
                    owner,
                    action="correct",
                    changes=history_changes,
                    note=note,
                    version=expected_version + 1,
                )
            )
            self.session.commit()
        except ConflictError:
            raise
        except Exception:
            self.session.rollback()
            raise
        self.session.refresh(record)
        return record

    def _claim(self, record: InvoiceRecord, owner: User, expected_version: int, values: dict[str, Any]) -> int:
        now = datetime.now(UTC)
        claimed = self.session.execute(
            update(InvoiceRecord)
            .where(
                InvoiceRecord.id == record.id,
                InvoiceRecord.user_id == owner.id,
                InvoiceRecord.version == expected_version,
            )
            .values(version=InvoiceRecord.version + 1, updated_at=now, **values)
        )
        return int(getattr(claimed, "rowcount", 0) or 0)

    def _owned_invoice(self, owner: User, invoice_id: str) -> InvoiceRecord:
        record = self.session.get(InvoiceRecord, invoice_id)
        if record is None or record.user_id != owner.id:
            raise NotFoundError("Invoice not found.")
        return record

    def _lines(self, invoice_id: str) -> list[InvoiceLineItem]:
        return list(
            self.session.scalars(
                select(InvoiceLineItem)
                .where(InvoiceLineItem.invoice_id == invoice_id)
                .order_by(InvoiceLineItem.position)
            )
        )

    def _apply_changes(
        self,
        record: InvoiceRecord,
        lines: list[InvoiceLineItem],
        changes: dict[str, Any],
    ) -> tuple[InvoiceData, list[InvoiceLineItemData] | None]:
        if not isinstance(changes, dict):
            raise ValidationError("Invoice changes must be an object.")
        unknown = set(changes) - _ALLOWED_FIELDS
        forbidden = set(changes) & _FORBIDDEN_FIELDS
        if unknown or forbidden:
            raise ValidationError("Invoice correction includes a field that cannot be changed.")
        payload = self._payload_from_record(record, lines)
        vendor = dict(payload["vendor"])
        customer = dict(payload["customer"])
        for field, value in changes.items():
            if field in _VENDOR_FIELDS:
                vendor[_VENDOR_FIELDS[field]] = value
            elif field in _CUSTOMER_FIELDS:
                customer[_CUSTOMER_FIELDS[field]] = value
            elif field != "line_items":
                payload[field] = value
        payload["vendor"] = vendor
        payload["customer"] = customer
        replace_lines: list[InvoiceLineItemData] | None = None
        if "line_items" in changes:
            raw_lines = changes["line_items"]
            if not isinstance(raw_lines, list):
                raise ValidationError("Line items must be a list.")
            try:
                replace_lines = [InvoiceLineItemData.model_validate(item) for item in raw_lines]
            except PydanticValidationError as exc:
                raise ValidationError("Invoice correction is not valid.") from exc
            payload["line_items"] = [line.model_dump(mode="json") for line in replace_lines]
        try:
            invoice = InvoiceData.model_validate(payload)
        except PydanticValidationError as exc:
            raise ValidationError("Invoice correction is not valid.") from exc
        return invoice, replace_lines

    def _payload_from_record(self, record: InvoiceRecord, lines: list[InvoiceLineItem]) -> dict[str, Any]:
        payment = record.payment if isinstance(record.payment, dict) else {}
        return {
            "document_id": record.document_id,
            "document_type": record.document_type,
            "source_type": record.source_type,
            "document_number": record.document_number,
            "vendor": {
                "name": record.vendor_name,
                "tax_id": record.vendor_tax_id,
                "address": record.vendor_address,
            },
            "customer": {
                "name": record.customer_name,
                "tax_id": record.customer_tax_id,
                "address": record.customer_address,
            },
            "document_date": record.document_date,
            "due_date": record.due_date,
            "currency": record.currency,
            "subtotal": self._original_decimal(record, "subtotal", record.subtotal),
            "discount": self._original_decimal(record, "discount", record.discount),
            "tax": self._original_decimal(record, "tax", record.tax),
            "shipping": self._original_decimal(record, "shipping", record.shipping),
            "total": self._original_decimal(record, "total", record.total),
            "amount_paid": self._original_decimal(record, "amount_paid", record.amount_paid),
            "balance_due": self._original_decimal(record, "balance_due", record.balance_due),
            "line_items": [self._line_payload(line) for line in lines],
            "payment": payment,
            "notes": record.notes,
            "extraction": {
                "provider": record.extraction_provider,
                "model": record.extraction_model,
                "source_pages": list(record.source_pages or []),
                "confidence_level": record.confidence_level,
            },
            "review_status": "pending",
        }

    def _line_payload(self, line: InvoiceLineItem) -> dict[str, Any]:
        return {
            "description": line.description,
            "sku": line.sku,
            "quantity": line.quantity,
            "unit": line.unit,
            "unit_price": line.unit_price,
            "discount": line.discount,
            "tax": line.tax,
            "amount": line.amount,
            "source_page": line.source_page,
        }

    def _revalidate(self, owner: User, record: InvoiceRecord, invoice: InvoiceData) -> InvoiceValidation:
        tax_treatment = self._snapshot_tax_treatment(record)
        candidate_payload = invoice.model_dump()
        candidate_payload.pop("schema_version", None)
        candidate_payload.pop("id", None)
        candidate_payload.pop("batch_id", None)
        candidate_payload.pop("document_id", None)
        candidate_payload.pop("source_type", None)
        candidate_payload.pop("extraction", None)
        candidate_payload.pop("validation", None)
        candidate_payload.pop("review_status", None)
        candidate_payload.pop("created_at", None)
        candidate_payload.pop("updated_at", None)
        candidate_payload["tax_treatment"] = tax_treatment
        try:
            candidate = InvoiceExtractionCandidate.model_validate(candidate_payload)
        except PydanticValidationError as exc:
            raise ValidationError("Invoice correction is not valid.") from exc
        validation = validate_invoice_financials(candidate, invoice)
        return self._with_duplicate_warning(owner, record, invoice, validation)

    def _snapshot_tax_treatment(self, record: InvoiceRecord) -> str | None:
        raw = (record.extraction_snapshot or {}).get("tax_treatment")
        if raw in _TAX_TREATMENTS:
            return raw
        return None

    def _with_duplicate_warning(
        self,
        owner: User,
        record: InvoiceRecord,
        invoice: InvoiceData,
        validation: InvoiceValidation,
    ) -> InvoiceValidation:
        fingerprint = duplicate_fingerprint(
            user_id=owner.id,
            vendor_name=invoice.vendor.name,
            document_number=invoice.document_number,
            document_date=invoice.document_date,
            currency=invoice.currency,
            total=invoice.total,
        )
        if fingerprint is None or any(item.code == "possible_duplicate" for item in validation.warnings):
            return validation
        persistence = InvoicePersistenceService(self.session)
        rows = self.session.scalars(select(InvoiceRecord).where(InvoiceRecord.user_id == owner.id))
        for row in rows:
            if row.id == record.id:
                continue
            if persistence._fingerprint_for_record(owner.id, row) != fingerprint:
                continue
            warnings = list(validation.warnings)
            warnings.append(
                InvoiceFinding(
                    code="possible_duplicate",
                    message="A document with the same fingerprint already exists for this user.",
                    field="document_number",
                    source_pages=list(invoice.extraction.source_pages),
                )
            )
            status = validation.status if validation.status == "invalid" else "warning"
            return InvoiceValidation(status=status, warnings=warnings, errors=list(validation.errors))
        return validation

    def _corrected_values(self, invoice: InvoiceData, validation: InvoiceValidation) -> dict[str, Any]:
        return {
            "review_status": "corrected",
            "document_type": invoice.document_type,
            "source_type": invoice.source_type,
            "document_number": invoice.document_number,
            "vendor_name": invoice.vendor.name,
            "vendor_tax_id": invoice.vendor.tax_id,
            "vendor_address": invoice.vendor.address,
            "customer_name": invoice.customer.name,
            "customer_tax_id": invoice.customer.tax_id,
            "customer_address": invoice.customer.address,
            "document_date": invoice.document_date,
            "due_date": invoice.due_date,
            "currency": invoice.currency,
            "subtotal": invoice.subtotal,
            "discount": invoice.discount,
            "tax": invoice.tax,
            "shipping": invoice.shipping,
            "total": invoice.total,
            "amount_paid": invoice.amount_paid,
            "balance_due": invoice.balance_due,
            "payment": invoice.payment.model_dump(mode="json"),
            "notes": invoice.notes,
            "validation_status": validation.status,
            "validation_warnings": [item.model_dump(mode="json") for item in validation.warnings],
            "validation_errors": [item.model_dump(mode="json") for item in validation.errors],
        }

    def _history_changes(
        self,
        baseline: InvoiceData,
        invoice: InvoiceData,
        requested: dict[str, Any],
        replace_lines: list[InvoiceLineItemData] | None,
    ) -> dict[str, Any]:
        fields: dict[str, dict[str, Any]] = {}
        before_by_field = self._after_by_field(baseline)
        after_by_field = self._after_by_field(invoice)
        for field in _HEADER_FIELDS:
            if field not in requested:
                continue
            before = _json_ready(before_by_field[field])
            after = _json_ready(after_by_field[field])
            if before != after:
                fields[field] = {"before": before, "after": after}
        changes: dict[str, Any] = {"fields": fields}
        if replace_lines is not None:
            before_lines = [_json_ready(line.model_dump()) for line in baseline.line_items]
            after_lines = [_json_ready(self._stored_line(line).model_dump()) for line in replace_lines]
            if before_lines != after_lines:
                changes["line_items"] = {"before": before_lines, "after": after_lines}
        return changes

    def _stored_line(self, line: InvoiceLineItemData) -> InvoiceLineItemData:
        if line.description is not None:
            return line
        return line.model_copy(update={"description": ""})

    def _original_decimal(self, record: InvoiceRecord, field: str, column: Decimal | None) -> Decimal | None:
        if column is None:
            return None
        snapshot_invoice = (record.extraction_snapshot or {}).get("invoice")
        raw = snapshot_invoice.get(field) if isinstance(snapshot_invoice, dict) else None
        parsed = _same_decimal(raw, column)
        if parsed is not None:
            return parsed
        reviews = self.session.scalars(
            select(InvoiceReview).where(InvoiceReview.invoice_id == record.id).order_by(InvoiceReview.version)
        )
        for review in reversed(list(reviews)):
            fields = review.changes.get("fields") if isinstance(review.changes, dict) else None
            after = fields.get(field, {}).get("after") if isinstance(fields, dict) else None
            parsed = _same_decimal(after, column)
            if parsed is not None:
                return parsed
        return column

    def _after_by_field(self, invoice: InvoiceData) -> dict[str, Any]:
        return {
            "document_type": invoice.document_type,
            "source_type": invoice.source_type,
            "document_number": invoice.document_number,
            "vendor_name": invoice.vendor.name,
            "vendor_tax_id": invoice.vendor.tax_id,
            "vendor_address": invoice.vendor.address,
            "customer_name": invoice.customer.name,
            "customer_tax_id": invoice.customer.tax_id,
            "customer_address": invoice.customer.address,
            "document_date": invoice.document_date,
            "due_date": invoice.due_date,
            "currency": invoice.currency,
            "subtotal": invoice.subtotal,
            "discount": invoice.discount,
            "tax": invoice.tax,
            "shipping": invoice.shipping,
            "total": invoice.total,
            "amount_paid": invoice.amount_paid,
            "balance_due": invoice.balance_due,
            "payment": invoice.payment.model_dump(mode="json"),
            "notes": invoice.notes,
        }

    def _history(
        self,
        record: InvoiceRecord,
        owner: User,
        *,
        action: str,
        changes: dict[str, Any],
        note: str | None,
        version: int,
    ) -> InvoiceReview:
        return InvoiceReview(
            invoice_id=record.id,
            user_id=owner.id,
            reviewer_user_id=owner.id,
            action=action,
            changes=changes,
            note=note,
            version=version,
        )

    def _line(self, invoice_id: str, position: int, line: InvoiceLineItemData) -> InvoiceLineItem:
        return InvoiceLineItem(
            invoice_id=invoice_id,
            position=position,
            description="" if line.description is None else line.description,
            sku=line.sku,
            quantity=line.quantity,
            unit=line.unit,
            unit_price=line.unit_price,
            discount=line.discount,
            tax=line.tax,
            amount=line.amount,
            source_page=line.source_page,
        )

    def _require_version(self, expected_version: int) -> None:
        if isinstance(expected_version, bool) or not isinstance(expected_version, int) or expected_version < 1:
            raise ValidationError("expected_version must be a positive integer.")

    def _require_note(self, note: str | None) -> str | None:
        if note is None:
            return None
        if not isinstance(note, str):
            raise ValidationError("Review note must be a string.")
        return note


def _same_decimal(raw: Any, column: Decimal) -> Decimal | None:
    if not isinstance(raw, str):
        return None
    try:
        parsed = Decimal(raw)
    except InvalidOperation:
        return None
    if parsed == column:
        return parsed
    return None


def _json_ready(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value
