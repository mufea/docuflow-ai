"""Internal invoice persistence. No public API, job wiring, review workflow, or credit charges."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.invoices.financial import duplicate_fingerprint
from docuflow.invoices.reader import InvoiceReadResult
from docuflow.invoices.schemas import (
    InvoiceData,
    InvoiceExtractionCandidate,
    InvoiceFinding,
    InvoiceLineItemData,
    InvoiceValidation,
)
from docuflow.models import Document, InvoiceBatch, InvoiceLineItem, InvoiceRecord, User

_IDEMPOTENCY_KEY_MAX = 80


class InvoicePersistenceService:
    """Persist one invoice and its line items for a batch the caller already owns.

    By default the service commits its own transaction. Pass ``commit=False`` to flush into
    the caller's transaction, which is how the job runner keeps the invoice in the same
    commit as job completion. A failure of a self-committed write rolls that transaction
    back, so a record is never stored without its line items. Repeated persistence of the
    same batch and document returns the original row and does not rewrite the extraction snapshot.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_batch(
        self,
        owner: User,
        *,
        document_ids: list[str],
        idempotency_key: str | None = None,
        options: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> InvoiceBatch:
        self._validate_document_ids(document_ids)
        request_options = self._validate_options(options)
        if idempotency_key is not None and len(idempotency_key) > _IDEMPOTENCY_KEY_MAX:
            raise ValidationError("Idempotency key is too long.")
        for document_id in document_ids:
            self._owned_document(owner, document_id)
        if idempotency_key is not None:
            existing = self._batch_for_key(owner.id, idempotency_key)
            if existing is not None:
                self._require_same_batch_request(existing, document_ids, request_options)
                return existing
        batch = InvoiceBatch(
            user_id=owner.id,
            idempotency_key=idempotency_key,
            status="queued",
            total_documents=len(document_ids),
            processed_documents=0,
            failed_documents=0,
            options=self._stored_options(document_ids, request_options),
        )
        try:
            self.session.add(batch)
            if commit:
                self.session.commit()
            else:
                self.session.flush()
        except IntegrityError:
            if not commit:
                raise
            self.session.rollback()
            if idempotency_key is None:
                raise
            existing = self._batch_for_key(owner.id, idempotency_key)
            if existing is None:
                raise
            self._require_same_batch_request(existing, document_ids, request_options)
            return existing
        self.session.refresh(batch)
        return batch

    def persist_extraction(
        self,
        owner: User,
        *,
        batch_id: str,
        document_id: str,
        result: InvoiceReadResult,
        commit: bool = True,
    ) -> InvoiceRecord:
        batch = self._owned_batch(owner, batch_id)
        document = self._owned_document(owner, document_id)
        self._require_batch_document(batch, document.id)
        if result.invoice.document_id != document.id:
            raise ValidationError("Extraction document id does not match the document.")
        self._reject_recorded_failure(batch, document.id)
        existing = self._existing_record(batch.id, document.id)
        if existing is not None:
            return existing

        snapshot = self._snapshot(result)
        invoice = result.invoice.model_copy(deep=True)
        self._apply_duplicate_warning(owner, invoice, result.fingerprint)
        record = self._build_record(owner, batch, document, invoice, snapshot)
        try:
            self.session.add(record)
            self.session.flush()
            for position, line in enumerate(invoice.line_items):
                self.session.add(self._build_line(record.id, position, line))
            self._mark_processed(batch)
            if commit:
                self.session.commit()
            else:
                self.session.flush()
        except IntegrityError:
            if not commit:
                raise
            self.session.rollback()
            raced = self._existing_record(batch.id, document.id)
            if raced is not None:
                return raced
            raise
        except Exception:
            if commit:
                self.session.rollback()
            raise
        self.session.refresh(record)
        self.session.refresh(batch)
        return record

    def record_document_failure(self, owner: User, *, batch_id: str, document_id: str) -> InvoiceBatch:
        """Count a document that produced no invoice. Does not write an invoice or line items."""
        batch = self._owned_batch(owner, batch_id)
        document = self._owned_document(owner, document_id)
        self._require_batch_document(batch, document.id)
        if self._existing_record(batch.id, document.id) is not None:
            raise ConflictError("This document already has a persisted invoice.")
        options = dict(batch.options or {})
        failed_ids = list(options.get("failed_document_ids") or [])
        if document.id in failed_ids:
            return batch
        failed_ids.append(document.id)
        options["failed_document_ids"] = failed_ids
        batch.options = options
        batch.failed_documents += 1
        self._refresh_status(batch)
        self.session.commit()
        self.session.refresh(batch)
        return batch

    def _validate_document_ids(self, document_ids: list[str]) -> None:
        if not document_ids:
            raise ValidationError("At least one document is required.")
        if any(not isinstance(document_id, str) or not document_id for document_id in document_ids):
            raise ValidationError("Document ids must be non-empty strings.")
        if len(document_ids) != len(set(document_ids)):
            raise ValidationError("Duplicate document ids are not allowed.")

    def _validate_options(self, options: dict[str, Any] | None) -> dict[str, Any]:
        request_options = {} if options is None else options
        if not isinstance(request_options, dict):
            raise ValidationError("Batch options must be a JSON object.")
        try:
            json.dumps(request_options, sort_keys=True)
        except TypeError as exc:
            raise ValidationError("Batch options must be JSON serializable.") from exc
        return request_options

    def _stored_options(self, document_ids: list[str], request_options: dict[str, Any]) -> dict[str, Any]:
        return {"document_ids": list(document_ids), "request_options": request_options}

    def _batch_for_key(self, user_id: str, idempotency_key: str) -> InvoiceBatch | None:
        return self.session.scalar(
            select(InvoiceBatch).where(
                InvoiceBatch.user_id == user_id,
                InvoiceBatch.idempotency_key == idempotency_key,
            )
        )

    def _require_same_batch_request(
        self,
        batch: InvoiceBatch,
        document_ids: list[str],
        request_options: dict[str, Any],
    ) -> None:
        stored = batch.options or {}
        same_documents = sorted(stored.get("document_ids") or []) == sorted(document_ids)
        same_options = stored.get("request_options") == request_options
        if not same_documents or not same_options:
            raise ConflictError("A batch with this idempotency key already exists.")

    def _owned_batch(self, owner: User, batch_id: str) -> InvoiceBatch:
        batch = self.session.get(InvoiceBatch, batch_id)
        if batch is None or batch.user_id != owner.id:
            raise NotFoundError("Invoice batch not found.")
        return batch

    def _owned_document(self, owner: User, document_id: str) -> Document:
        document = self.session.get(Document, document_id)
        if document is None or document.deleted_at is not None or document.user_id != owner.id:
            raise NotFoundError("Document not found.")
        return document

    def _require_batch_document(self, batch: InvoiceBatch, document_id: str) -> None:
        document_ids = list((batch.options or {}).get("document_ids") or [])
        if document_id not in document_ids:
            raise ValidationError("Document is not part of this batch.")

    def _reject_recorded_failure(self, batch: InvoiceBatch, document_id: str) -> None:
        failed_ids = list((batch.options or {}).get("failed_document_ids") or [])
        if document_id in failed_ids:
            raise ConflictError("This document was already recorded as failed.")

    def _existing_record(self, batch_id: str, document_id: str) -> InvoiceRecord | None:
        return self.session.scalar(
            select(InvoiceRecord).where(
                InvoiceRecord.batch_id == batch_id,
                InvoiceRecord.document_id == document_id,
            )
        )

    def _snapshot(self, result: InvoiceReadResult) -> dict[str, Any]:
        return {
            "invoice": result.invoice.model_dump(mode="json"),
            "raw_parsed": result.raw_parsed,
            "page_sources": self._page_provenance(result.page_sources),
            "fingerprint": result.fingerprint,
            "tax_treatment": self._tax_treatment(result.raw_parsed),
        }

    def _page_provenance(self, page_sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        provenance: list[dict[str, Any]] = []
        for item in page_sources:
            if "page" not in item:
                raise ValidationError("Page provenance is missing a page number.")
            provenance.append({"page": item["page"], "processing_method": item.get("processing_method")})
        return provenance

    def _tax_treatment(self, raw_parsed: Any) -> str | None:
        if not isinstance(raw_parsed, dict):
            raise ValidationError("Extraction raw_parsed must be an object.")
        try:
            candidate = InvoiceExtractionCandidate.model_validate(raw_parsed)
        except PydanticValidationError as exc:
            raise ValidationError("Extraction raw_parsed does not match the invoice candidate schema.") from exc
        return candidate.tax_treatment

    def _apply_duplicate_warning(self, owner: User, invoice: InvoiceData, fingerprint: str | None) -> None:
        if not fingerprint:
            return
        rows = self.session.scalars(select(InvoiceRecord).where(InvoiceRecord.user_id == owner.id))
        for row in rows:
            other = self._fingerprint_for_record(owner.id, row)
            if other != fingerprint:
                continue
            warnings = list(invoice.validation.warnings)
            warnings.append(
                InvoiceFinding(
                    code="possible_duplicate",
                    message="A document with the same fingerprint already exists for this user.",
                    field="document_number",
                    source_pages=list(invoice.extraction.source_pages),
                )
            )
            status = invoice.validation.status if invoice.validation.status == "invalid" else "warning"
            invoice.validation = InvoiceValidation(
                status=status,
                warnings=warnings,
                errors=list(invoice.validation.errors),
            )
            return

    def _fingerprint_for_record(self, user_id: str, row: InvoiceRecord) -> str | None:
        """Recompute a fingerprint from the snapshot's original decimal strings.

        Numeric columns may come back with a different scale than the extracted Decimal,
        which would change ``format(total, "f")`` and hide a real duplicate.
        """
        snapshot_invoice = (row.extraction_snapshot or {}).get("invoice")
        if not isinstance(snapshot_invoice, dict):
            snapshot_invoice = {}
        vendor = snapshot_invoice.get("vendor")
        vendor_name = vendor.get("name") if isinstance(vendor, dict) else row.vendor_name
        document_number = snapshot_invoice.get("document_number", row.document_number)
        document_date = self._snapshot_date(snapshot_invoice.get("document_date"), row.document_date)
        currency = snapshot_invoice.get("currency", row.currency)
        total = self._snapshot_decimal(snapshot_invoice, row.total)
        return duplicate_fingerprint(
            user_id=user_id,
            vendor_name=vendor_name if isinstance(vendor_name, str) else None,
            document_number=document_number if isinstance(document_number, str) else None,
            document_date=document_date,
            currency=currency if isinstance(currency, str) else None,
            total=total,
        )

    def _snapshot_date(self, raw: Any, fallback: date | None) -> date | None:
        if isinstance(raw, str):
            try:
                return date.fromisoformat(raw)
            except ValueError:
                return fallback
        return fallback

    def _snapshot_decimal(self, snapshot_invoice: dict[str, Any], fallback: Decimal | None) -> Decimal | None:
        if "total" not in snapshot_invoice:
            return fallback
        raw = snapshot_invoice.get("total")
        if isinstance(raw, str):
            return Decimal(raw)
        if isinstance(raw, Decimal):
            return raw
        return None

    def _build_record(
        self,
        owner: User,
        batch: InvoiceBatch,
        document: Document,
        invoice: InvoiceData,
        snapshot: dict[str, Any],
    ) -> InvoiceRecord:
        return InvoiceRecord(
            user_id=owner.id,
            batch_id=batch.id,
            document_id=document.id,
            schema_version=invoice.schema_version,
            document_type=invoice.document_type,
            source_type=invoice.source_type,
            document_number=invoice.document_number,
            vendor_name=invoice.vendor.name,
            vendor_tax_id=invoice.vendor.tax_id,
            vendor_address=invoice.vendor.address,
            customer_name=invoice.customer.name,
            customer_tax_id=invoice.customer.tax_id,
            customer_address=invoice.customer.address,
            document_date=invoice.document_date,
            due_date=invoice.due_date,
            currency=invoice.currency,
            subtotal=invoice.subtotal,
            discount=invoice.discount,
            tax=invoice.tax,
            shipping=invoice.shipping,
            total=invoice.total,
            amount_paid=invoice.amount_paid,
            balance_due=invoice.balance_due,
            payment=invoice.payment.model_dump(mode="json"),
            notes=invoice.notes,
            extraction_provider=invoice.extraction.provider,
            extraction_model=invoice.extraction.model,
            source_pages=list(invoice.extraction.source_pages),
            confidence_level=invoice.extraction.confidence_level,
            validation_status=invoice.validation.status,
            validation_warnings=[item.model_dump(mode="json") for item in invoice.validation.warnings],
            validation_errors=[item.model_dump(mode="json") for item in invoice.validation.errors],
            extraction_snapshot=snapshot,
            review_status="pending",
            version=1,
        )

    def _build_line(self, invoice_id: str, position: int, line: InvoiceLineItemData) -> InvoiceLineItem:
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

    def _mark_processed(self, batch: InvoiceBatch) -> None:
        batch.processed_documents += 1
        self._refresh_status(batch)

    def _refresh_status(self, batch: InvoiceBatch) -> None:
        now = datetime.now(UTC)
        finished = batch.processed_documents + batch.failed_documents
        if batch.started_at is None and finished > 0:
            batch.started_at = now
        if finished < batch.total_documents:
            batch.status = "processing" if finished else "queued"
            return
        batch.completed_at = now
        batch.status = "failed" if batch.failed_documents else "completed"
