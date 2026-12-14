from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docuflow.billing.ledger import CreditService
from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.config import Settings
from docuflow.exceptions import AuthorizationError, ConflictError, JobStateError, NotFoundError, ValidationError
from docuflow.jobs.operations import JOB_OPERATIONS
from docuflow.models import CreditLedger, CreditReservation, Job, OperationCost, Plan, User
from docuflow.services.documents import DocumentService


def _is_unique_violation(exc: IntegrityError) -> bool:
    origin = exc.orig
    sqlstate = getattr(origin, "sqlstate", None) or getattr(origin, "pgcode", None)
    if sqlstate == "23505":
        return True
    message = str(origin).lower()
    return "unique" in message and "idempotency" in message


class JobService:
    def __init__(self, session: Session, documents: DocumentService, settings: Settings) -> None:
        self.session = session
        self.documents = documents
        self.settings = settings

    def create(
        self,
        user: User,
        *,
        operation: str,
        document_ids: list[str],
        params: dict[str, object],
        idempotency_key: str | None,
    ) -> Job:
        if operation not in JOB_OPERATIONS:
            raise ValidationError("Unknown processing operation.")
        if idempotency_key:
            existing = self._job_for_key(user.id, idempotency_key)
            if existing is not None:
                self._require_same_job_request(existing, operation=operation, document_ids=document_ids, params=params)
                return existing
        docs = [self.documents.get_owned(user, item) for item in document_ids]
        if not docs:
            raise ValidationError("At least one document is required.")
        plan = self.session.get(Plan, user.plan_slug)
        for doc in docs:
            if plan and doc.byte_size > plan.max_file_bytes:
                raise ValidationError("File exceeds the size limit for your plan.")
            if plan and doc.page_count and doc.page_count > plan.max_pages:
                raise ValidationError("Document exceeds the page limit for your plan.")
        cost_row = self.session.get(OperationCost, operation)
        cost = cost_row.credits if cost_row else DEFAULT_OPERATION_COSTS.get(operation, 1)
        job = Job(
            user_id=user.id,
            operation=operation,
            status="queued",
            params=params,
            input_document_ids=document_ids,
            idempotency_key=idempotency_key,
            credits_reserved=cost,
        )
        try:
            with self.session.begin_nested():
                self.session.add(job)
                self.session.flush()
        except IntegrityError as exc:
            if idempotency_key is None or not _is_unique_violation(exc):
                raise
            raced = self._job_for_key(user.id, idempotency_key)
            if raced is None:
                raise
            self._require_same_job_request(raced, operation=operation, document_ids=document_ids, params=params)
            return raced
        CreditService(self.session).reserve(user, cost, job_id=job.id)
        self.session.commit()
        self.session.refresh(job)
        return job

    def _job_for_key(self, user_id: str, idempotency_key: str) -> Job | None:
        return self.session.scalar(select(Job).where(Job.user_id == user_id, Job.idempotency_key == idempotency_key))

    @staticmethod
    def _require_same_job_request(
        job: Job, *, operation: str, document_ids: list[str], params: dict[str, object]
    ) -> None:
        same = (
            job.operation == operation
            and list(job.input_document_ids or []) == list(document_ids)
            and dict(job.params or {}) == dict(params)
        )
        if not same:
            raise ConflictError("A job with this idempotency key already exists.")

    def get_owned(self, user: User, job_id: str) -> Job:
        job = self.session.get(Job, job_id)
        if job is None:
            raise NotFoundError("Job not found.")
        if job.user_id != user.id and user.role != "admin":
            raise AuthorizationError("You cannot access this job.")
        return job

    def list_for_user(self, user: User, *, page: int = 1, page_size: int = 20) -> tuple[list[Job], int]:
        owned = Job.user_id == user.id
        total = self.session.scalar(select(func.count()).select_from(Job).where(owned)) or 0
        rows = list(
            self.session.scalars(
                select(Job).where(owned).order_by(Job.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        return rows, total

    def cancel(self, user: User, job_id: str) -> Job:
        job = self.get_owned(user, job_id)
        if job.status not in {"queued"}:
            raise JobStateError("Only queued jobs can be cancelled.")
        job.status = "cancelled"
        job.completed_at = datetime.now(UTC)
        CreditService(self.session).refund_reservation(user, job.credits_reserved, job_id=job.id)
        self.session.commit()
        return job

    def remove(self, user: User, job_id: str) -> None:
        job = self.get_owned(user, job_id)
        if job.user_id != user.id:
            raise AuthorizationError("You cannot remove this job.")
        if job.status not in {"completed", "failed", "cancelled"}:
            raise JobStateError("Only completed, failed, or cancelled jobs can be removed.")
        self._require_no_financial_history(job)

        result_document_ids = list(job.result_document_ids or [])
        queued_document_ids = self.documents.delete_records(user, result_document_ids)
        self.session.delete(job)
        self.session.commit()

        for document_id in queued_document_ids:
            self.documents.retry_storage_deletions(limit=1, document_id=document_id)

    def _require_no_financial_history(self, job: Job) -> None:
        """Refuse to delete a job that credit history still names.

        ``credit_reservations.job_id`` and ``credit_ledger.job_id`` are not
        foreign keys, so a hard delete would keep the financial rows and drop
        the job they describe. The check runs before any document or job
        delete. A database foreign key needs a separate migration.
        """
        if job.credits_reserved > 0 or job.credits_settled > 0:
            raise ConflictError("This job has credit history and cannot be removed.")
        if self.session.get(CreditReservation, job.id) is not None:
            raise ConflictError("This job has credit history and cannot be removed.")
        referenced = self.session.scalar(select(CreditLedger.id).where(CreditLedger.job_id == job.id).limit(1))
        if referenced is not None:
            raise ConflictError("This job has credit history and cannot be removed.")

    def mark_duplicate_conflict(self) -> None:
        raise ConflictError("A job with this idempotency key already exists.")
