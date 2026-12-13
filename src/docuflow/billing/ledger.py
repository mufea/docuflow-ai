from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docuflow.billing.domain import (
    LedgerEntryDraft,
    LedgerEntryType,
    ReservationStatus,
    month_grant_key,
    require_credit_integer,
    require_job_reference,
)
from docuflow.billing.plans import PricingPolicy
from docuflow.billing.wallet import insert_credit_account
from docuflow.exceptions import ConflictError, InsufficientCreditsError, ValidationError
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, Plan, User

logger = logging.getLogger("docuflow.billing")

_SETTLE_DESCRIPTION = "Settled job charge"
_RELEASE_DESCRIPTION = "Release reservation at settlement"
_REFUND_DESCRIPTION = "Refund reservation for failed or cancelled job"


@dataclass(frozen=True, slots=True)
class RefundResult:
    released: int = 0
    already_refunded: bool = False
    missing_reservation: bool = False
    skipped: bool = False
    settled: bool = False


class CreditService:
    """Post one tenant's wallet, ledger, and reservation changes.

    Each logical credit operation has one ledger key. ``uq_ledger_idempotency``
    rejects a second row with that key. A repeat with the same key and the same
    payload does not change the balance again. A repeat with the same key and a
    different payload raises ``ConflictError`` before any balance change.

    The keys are ``grant:{user_id}:{YYYY-MM}`` for the monthly allowance, with a
    legacy ``grant:{user_id}:{YYYY-MM-DD}`` row counting as that same month;
    ``reserve:{job_id}``; ``settle:{job_id}`` and ``release-settle:{job_id}``;
    and ``refund:{job_id}``. Explicit grants and payment grants keep the key
    their caller supplies. A second monthly call does not mint another grant
    when the plan allowance has changed, and it does not raise. A second refund
    of the same job is already refunded, including when the requested amount
    differs, because the refund key identifies the job rather than the amount.

    ``ensure_account`` locks the wallet with ``SELECT ... FOR UPDATE`` before it
    reads or writes balances, so reservation, settlement, release, and grants
    for one tenant run one at a time on PostgreSQL. ``version`` counts those
    writes. It is not a compare-and-swap. The caller commits or rolls back the
    session, so a balance change is stored with its ledger row and reservation
    update, or with neither.
    """

    def __init__(self, session: Session, *, policy: PricingPolicy | None = None) -> None:
        self.session = session
        self.policy = policy or PricingPolicy()
        if self.policy.allow_negative:
            raise ValidationError("Negative credit balances are not permitted.")

    def ensure_account(self, user: User) -> CreditAccount:
        allowance = self._allowance(user)
        if self.session.get(CreditAccount, user.id) is None:
            insert_credit_account(
                self.session,
                user_id=user.id,
                balance=0,
                reserved=0,
                period_allowance=allowance,
                period_used=0,
                version=1,
                period_start=_month_start(datetime.now(UTC)),
            )
        account = self._lock_user(user.id)
        self._sync_period(account, user, allowance)
        return account

    def reserve(self, user: User, amount: int, *, job_id: str) -> None:
        checked = require_credit_integer(amount, field="Reserved credits")
        if checked < 0:
            raise ConflictError("Cannot reserve a negative credit amount.")
        reference = require_job_reference(job_id)
        self._require_job_owner(user, reference)
        account = self.ensure_account(user)
        self._lock(account)
        if checked == 0:
            return
        description = f"Reserved {checked} credits"
        key = f"reserve:{reference}"
        if self._identical_entry(
            key,
            user_id=user.id,
            amount=0,
            entry_type=LedgerEntryType.RESERVE.value,
            description=description,
            job_id=reference,
            payment_id=None,
        ):
            return
        reservation = self.session.get(CreditReservation, reference)
        if reservation is not None:
            if self._same_active_hold(reservation, user.id, checked):
                return
            raise ConflictError("This job already has a credit reservation.")
        available = account.balance - account.reserved
        if checked > available:
            raise InsufficientCreditsError(
                "Not enough credits for this operation.",
                details={"required": checked, "available": max(available, 0)},
            )
        account.reserved += checked
        account.version += 1
        self._insert_entry(
            user_id=user.id,
            amount=0,
            entry_type=LedgerEntryType.RESERVE.value,
            description=description,
            idempotency_key=key,
            job_id=reference,
        )
        now = datetime.now(UTC)
        self.session.add(
            CreditReservation(
                job_id=reference,
                user_id=user.id,
                amount=checked,
                status=ReservationStatus.ACTIVE.value,
                settled_amount=0,
                created_at=now,
                updated_at=now,
            )
        )
        self.session.flush()

    def settle(self, user: User, amount: int, *, job_id: str) -> None:
        checked = require_credit_integer(amount, field="Settlement amount")
        if checked < 0:
            raise ValidationError("A credit settlement cannot be negative.")
        reference = require_job_reference(job_id)
        self._require_job_owner(user, reference)
        account = self.ensure_account(user)
        self._lock(account)
        settle_key = f"settle:{reference}"
        if self._identical_entry(
            settle_key,
            user_id=user.id,
            amount=-checked,
            entry_type=LedgerEntryType.SETTLE.value,
            description=_SETTLE_DESCRIPTION,
            job_id=reference,
            payment_id=None,
        ):
            return
        if self._ledger_row(f"refund:{reference}") is not None:
            logger.info("credit_settle_refused job_id=%s reason=already_refunded", reference)
            raise ConflictError(
                "Credits for this job were already refunded.",
                details={"job_id": reference, "reason": "already_refunded"},
            )
        reservation = self.session.get(CreditReservation, reference)
        release = 0
        if reservation is not None:
            if reservation.user_id != user.id:
                raise ConflictError("This job reservation belongs to another wallet.")
            if reservation.status != ReservationStatus.ACTIVE.value:
                raise ConflictError("This job reservation is no longer active.")
            if reservation.amount != checked:
                raise ConflictError("Settlement amount does not match the job reservation.")
            release = reservation.amount
        new_reserved = account.reserved - release
        new_balance = account.balance - checked
        if new_reserved < 0 or new_balance < 0 or new_reserved > new_balance:
            raise InsufficientCreditsError("Credit settlement would make the balance negative.")
        account.reserved = new_reserved
        account.balance = new_balance
        account.period_used += checked
        account.version += 1
        if reservation is not None:
            reservation.status = ReservationStatus.SETTLED.value
            reservation.settled_amount = checked
            reservation.updated_at = datetime.now(UTC)
        self._insert_entry(
            user_id=user.id,
            amount=-checked,
            entry_type=LedgerEntryType.SETTLE.value,
            description=_SETTLE_DESCRIPTION,
            idempotency_key=settle_key,
            job_id=reference,
        )
        if release:
            self._insert_entry(
                user_id=user.id,
                amount=0,
                entry_type=LedgerEntryType.RELEASE_RESERVE.value,
                description=_RELEASE_DESCRIPTION,
                idempotency_key=f"release-settle:{reference}",
                job_id=reference,
            )

    def refund_reservation(self, user: User, amount: int, *, job_id: str) -> RefundResult:
        """Release one job's hold without taking reserved credits from another job.

        Idempotent on ``refund:{job_id}``. A concurrent duplicate hits the unique
        ledger constraint and is treated as already refunded. A settled job is
        never refunded. Only this job's active hold is released.
        """
        checked = require_credit_integer(amount, field="Refund amount")
        if not self.policy.refund_failed_jobs or checked <= 0:
            return RefundResult(skipped=True)
        reference = require_job_reference(job_id)
        self._require_job_owner(user, reference)
        account = self.ensure_account(user)
        self._lock(account)
        if self._ledger_row(f"settle:{reference}") is not None:
            return RefundResult(skipped=True, settled=True)
        refund_key = f"refund:{reference}"
        if self._identical_entry(
            refund_key,
            user_id=user.id,
            amount=0,
            entry_type=LedgerEntryType.REFUND_RESERVE.value,
            description=_REFUND_DESCRIPTION,
            job_id=reference,
            payment_id=None,
        ):
            return RefundResult(already_refunded=True)
        reservation = self.session.get(CreditReservation, reference)
        if reservation is not None and reservation.user_id != user.id:
            raise ConflictError("This job reservation belongs to another wallet.")
        if reservation is not None and reservation.status == ReservationStatus.SETTLED.value:
            return RefundResult(skipped=True, settled=True)
        if reservation is not None and reservation.status == ReservationStatus.REFUNDED.value:
            return RefundResult(already_refunded=True)
        owned = reservation.amount if reservation is not None else 0
        release = min(owned, checked, max(account.reserved, 0))
        missing = reservation is None
        try:
            with self.session.begin_nested():
                if self._ledger_row(refund_key) is not None:
                    return RefundResult(already_refunded=True)
                if release > 0:
                    account.reserved -= release
                    account.version += 1
                if reservation is not None:
                    reservation.status = ReservationStatus.REFUNDED.value
                    reservation.updated_at = datetime.now(UTC)
                self._insert_entry(
                    user_id=user.id,
                    amount=0,
                    entry_type=LedgerEntryType.REFUND_RESERVE.value,
                    description=_REFUND_DESCRIPTION,
                    idempotency_key=refund_key,
                    job_id=reference,
                )
        except IntegrityError:
            self.session.refresh(account)
            return RefundResult(already_refunded=True)
        return RefundResult(released=release, missing_reservation=missing)

    def grant(
        self, user: User, amount: int, *, reason: str, idempotency_key: str, payment_id: str | None = None
    ) -> None:
        checked = require_credit_integer(amount, field="Grant amount")
        if checked <= 0:
            raise ConflictError("Grant amount must be positive.")
        account = self.ensure_account(user)
        self._lock(account)
        if self._identical_entry(
            idempotency_key,
            user_id=user.id,
            amount=checked,
            entry_type=LedgerEntryType.GRANT.value,
            description=reason,
            job_id=None,
            payment_id=payment_id,
        ):
            return
        account.balance += checked
        self._insert_entry(
            user_id=user.id,
            amount=checked,
            entry_type=LedgerEntryType.GRANT.value,
            description=reason,
            idempotency_key=idempotency_key,
            payment_id=payment_id,
        )

    def available(self, user: User) -> int:
        account = self.ensure_account(user)
        return account.balance - account.reserved

    def _allowance(self, user: User) -> int:
        plan = self.session.get(Plan, user.plan_slug)
        allowance = plan.monthly_credits if plan else 0
        if isinstance(allowance, bool) or not isinstance(allowance, int) or allowance < 0:
            raise ValidationError("Period allowance cannot be negative.")
        return allowance

    def _sync_period(self, account: CreditAccount, user: User, allowance: int) -> None:
        now = datetime.now(UTC)
        start = account.period_start
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        if now.year != start.year or now.month != start.month:
            start = _month_start(now)
            account.period_start = start
            account.period_allowance = allowance
            account.period_used = 0
            description = "Monthly credit refresh"
        else:
            description = f"Monthly allowance for {user.plan_slug}"
        if self._period_grant_exists(account.user_id, start):
            return
        account.balance += allowance
        account.period_allowance = allowance
        self._insert_entry(
            user_id=account.user_id,
            amount=allowance,
            entry_type=LedgerEntryType.GRANT.value,
            description=description,
            idempotency_key=month_grant_key(account.user_id, start),
        )

    def _period_grant_exists(self, user_id: str, period_start: datetime) -> bool:
        canonical = month_grant_key(user_id, period_start)
        legacy_prefix = f"{canonical}-"
        row = self.session.scalar(
            select(CreditLedger.id).where(
                CreditLedger.user_id == user_id,
                CreditLedger.entry_type == LedgerEntryType.GRANT.value,
                or_(
                    CreditLedger.idempotency_key == canonical,
                    CreditLedger.idempotency_key.startswith(legacy_prefix),
                ),
            )
        )
        return row is not None

    def _require_job_owner(self, user: User, job_id: str) -> None:
        """Reject a financial operation aimed at another account's job.

        A missing job row is left unchanged so a deleted job can still be
        reconciled. A row that exists must belong to this wallet.
        """
        job = self.session.get(Job, job_id)
        if job is not None and job.user_id != user.id:
            raise ConflictError("This job belongs to another account.")

    def _lock(self, account: CreditAccount) -> None:
        self._lock_user(account.user_id)

    def _lock_user(self, user_id: str) -> CreditAccount:
        account = self.session.scalar(select(CreditAccount).where(CreditAccount.user_id == user_id).with_for_update())
        if account is None:
            raise ConflictError("Credit wallet could not be opened.")
        self.session.refresh(account)
        return account

    def _ledger_row(self, idempotency_key: str) -> CreditLedger | None:
        return self.session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key))

    def _identical_entry(
        self,
        idempotency_key: str,
        *,
        user_id: str,
        amount: int,
        entry_type: str,
        description: str,
        job_id: str | None,
        payment_id: str | None,
    ) -> CreditLedger | None:
        existing = self._ledger_row(idempotency_key)
        if existing is None:
            return None
        same = (
            existing.user_id == user_id
            and existing.amount == amount
            and existing.entry_type == entry_type
            and existing.description == description
            and existing.job_id == job_id
            and existing.payment_id == payment_id
        )
        if not same:
            raise ConflictError("Ledger transaction identifier is already used.")
        return existing

    def _insert_entry(
        self,
        *,
        user_id: str,
        amount: int,
        entry_type: str,
        description: str,
        idempotency_key: str,
        job_id: str | None = None,
        payment_id: str | None = None,
    ) -> CreditLedger:
        draft = LedgerEntryDraft(
            entry_type=LedgerEntryType(entry_type),
            amount=amount,
            idempotency_key=idempotency_key,
            description=description,
            job_id=job_id,
            payment_id=payment_id,
        )
        entry = CreditLedger(
            user_id=user_id,
            amount=draft.amount,
            entry_type=draft.entry_type.value,
            job_id=draft.job_id,
            payment_id=draft.payment_id,
            description=draft.description,
            idempotency_key=draft.idempotency_key,
        )
        self.session.add(entry)
        self.session.flush()
        return entry

    @staticmethod
    def _same_active_hold(reservation: CreditReservation, user_id: str, amount: int) -> bool:
        return (
            reservation.user_id == user_id
            and reservation.amount == amount
            and reservation.status == ReservationStatus.ACTIVE.value
        )


def _month_start(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
