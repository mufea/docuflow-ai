"""Decide whether an unresolved credit hold may be settled or released.

The decision is not stored. A hold is never released because it is old.
``queued`` jobs stay for ``recover_queued_jobs``. A ``processing`` job with a
fresh heartbeat or start time stays untouched. A stale ``processing`` job is
left for the existing timeout cleanup, which is what fails it. This service
settles a completed job or releases a failed or cancelled job only when the
reservation, the job, and the ledger keys agree. Conflicting records are
reported and left unchanged.

``run_runtime_cleanup`` calls ``recover_active`` on the existing cleanup
schedule. No separate scheduler is started.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from docuflow.billing.domain import ReservationStatus
from docuflow.billing.ledger import CreditService
from docuflow.exceptions import ConflictError, InsufficientCreditsError, ValidationError
from docuflow.jobs.clock import as_utc
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, Job, User

logger = logging.getLogger("docuflow.billing")

_SUCCESS = "completed"
_RELEASE_STATUSES = frozenset({"failed", "cancelled"})
_APPLY = frozenset({"SAFE_TO_SETTLE", "SAFE_TO_RELEASE"})


class RecoveryDecision(StrEnum):
    """In-memory recovery outcome. It is not a database status."""

    NO_ACTION_RUNNING = "NO_ACTION_RUNNING"
    ALREADY_SETTLED = "ALREADY_SETTLED"
    ALREADY_RELEASED = "ALREADY_RELEASED"
    SAFE_TO_SETTLE = "SAFE_TO_SETTLE"
    SAFE_TO_RELEASE = "SAFE_TO_RELEASE"
    REQUIRES_RETRY = "REQUIRES_RETRY"
    REQUIRES_MANUAL_REVIEW = "REQUIRES_MANUAL_REVIEW"
    RECOVERY_BLOCKED = "RECOVERY_BLOCKED"


@dataclass(frozen=True, slots=True)
class ReservationRecovery:
    job_id: str
    user_id: str | None
    reservation_status: str | None
    job_status: str | None
    decision: RecoveryDecision
    reason: str
    applied: bool = False


class CreditReservationRecovery:
    def __init__(self, session: Session, *, heartbeat_fresh_after: datetime | None = None) -> None:
        self.session = session
        self.heartbeat_fresh_after = heartbeat_fresh_after

    def assess(self, job_id: str) -> ReservationRecovery:
        """Read the job, hold, and ledger keys. Do not change them."""
        job = self.session.get(Job, job_id)
        reservation = self.session.get(CreditReservation, job_id)
        return self._decide(job, reservation)

    def apply(self, job_id: str, *, commit: bool = False, owner: User | None = None) -> ReservationRecovery:
        """Settle or release one hold when the decision says that is safe.

        The job row is locked before the wallet. That is the same order as the
        runner. A conflicting write rolls back only this attempt. ``owner``
        limits the call to that account. The cleanup worker omits it and
        recovers every tenant.
        """
        job = self.session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        reservation = self.session.scalar(
            select(CreditReservation).where(CreditReservation.job_id == job_id).with_for_update()
        )
        decision = self._decide(job, reservation)
        refused = self._caller_refused(owner, job, reservation, decision)
        if refused is not None:
            self._log(refused)
            return refused
        if decision.decision.value not in _APPLY:
            self._log(decision)
            return decision
        if reservation is None:
            blocked = self._blocked(decision, "reservation_missing")
            self._log(blocked)
            return blocked
        user = self.session.get(User, reservation.user_id)
        account = self.session.get(CreditAccount, reservation.user_id)
        if user is None or account is None:
            blocked = self._blocked(decision, "wallet_missing")
            self._log(blocked)
            return blocked
        try:
            # A write starts the outer transaction before the savepoint. On
            # SQLite a savepoint opened after only a SELECT is committed on
            # release, so a caller rollback would not undo the settlement.
            self.session.execute(
                text("UPDATE credit_accounts SET version = version WHERE user_id = :user_id"),
                {"user_id": reservation.user_id},
            )
            with self.session.begin_nested():
                applied = self._post(user, job, reservation, decision)
        except (ConflictError, InsufficientCreditsError, ValidationError):
            blocked = self._blocked(decision, "recovery_conflict")
            self._log(blocked)
            return blocked
        if commit and applied.applied:
            self.session.commit()
        self._log(applied)
        return applied

    def recover_active(
        self,
        *,
        limit: int = 100,
        commit: bool = False,
        heartbeat: Callable[[], bool] | None = None,
        owner: User | None = None,
    ) -> tuple[ReservationRecovery, ...]:
        """Recover active holds, oldest first. Age does not select them for release.

        Pass ``owner`` to stay inside one account. The cleanup worker omits it.
        """
        cap = max(0, int(limit))
        if cap == 0:
            return ()
        query = (
            select(CreditReservation)
            .where(CreditReservation.status == ReservationStatus.ACTIVE.value)
            .order_by(CreditReservation.created_at.asc(), CreditReservation.job_id.asc())
            .limit(cap)
        )
        if owner is not None:
            query = query.where(CreditReservation.user_id == owner.id)
        rows = list(self.session.scalars(query))
        found: list[ReservationRecovery] = []
        for row in rows:
            if heartbeat is not None and not heartbeat():
                break
            found.append(self.apply(row.job_id, commit=commit, owner=owner))
        return tuple(found)

    def _post(
        self,
        user: User,
        job: Job | None,
        reservation: CreditReservation,
        decision: ReservationRecovery,
    ) -> ReservationRecovery:
        amount = reservation.amount
        if decision.decision is RecoveryDecision.SAFE_TO_SETTLE:
            CreditService(self.session).settle(user, amount, job_id=reservation.job_id)
            self.session.refresh(reservation)
            if reservation.status != ReservationStatus.SETTLED.value:
                raise ConflictError("Settlement did not resolve the hold.")
            if job is not None:
                job.credits_settled = amount
            return ReservationRecovery(
                job_id=decision.job_id,
                user_id=decision.user_id,
                reservation_status=reservation.status,
                job_status=decision.job_status,
                decision=RecoveryDecision.SAFE_TO_SETTLE,
                reason=decision.reason,
                applied=True,
            )
        result = CreditService(self.session).refund_reservation(user, amount, job_id=reservation.job_id)
        self.session.refresh(reservation)
        if result.settled or result.skipped or reservation.status != ReservationStatus.REFUNDED.value:
            raise ConflictError("Release did not resolve the hold.")
        if result.already_refunded and result.released == 0:
            return ReservationRecovery(
                job_id=decision.job_id,
                user_id=decision.user_id,
                reservation_status=reservation.status,
                job_status=decision.job_status,
                decision=RecoveryDecision.ALREADY_RELEASED,
                reason="already_released",
                applied=False,
            )
        return ReservationRecovery(
            job_id=decision.job_id,
            user_id=decision.user_id,
            reservation_status=reservation.status,
            job_status=decision.job_status,
            decision=RecoveryDecision.SAFE_TO_RELEASE,
            reason=decision.reason,
            applied=True,
        )

    def _decide(self, job: Job | None, reservation: CreditReservation | None) -> ReservationRecovery:
        job_id = job.id if job is not None else (reservation.job_id if reservation is not None else "")
        user_id = reservation.user_id if reservation is not None else (job.user_id if job is not None else None)
        reservation_status = reservation.status if reservation is not None else None
        job_status = job.status if job is not None else None
        if reservation is None and job is None:
            return self._make(job_id, None, None, None, RecoveryDecision.REQUIRES_MANUAL_REVIEW, "job_missing")
        if reservation is not None and job is not None and reservation.user_id != job.user_id:
            return self._make(
                job_id,
                reservation.user_id,
                reservation_status,
                job_status,
                RecoveryDecision.RECOVERY_BLOCKED,
                "owner_mismatch",
            )
        keys = self._ledger(job_id)
        settle = keys.get(f"settle:{job_id}")
        refund = keys.get(f"refund:{job_id}")
        if settle is not None and refund is not None:
            return self._make(
                job_id,
                user_id,
                reservation_status,
                job_status,
                RecoveryDecision.RECOVERY_BLOCKED,
                "settle_and_refund_present",
            )
        for row in keys.values():
            owner = reservation.user_id if reservation is not None else (job.user_id if job is not None else None)
            if owner is not None and row.user_id != owner:
                return self._make(
                    job_id,
                    user_id,
                    reservation_status,
                    job_status,
                    RecoveryDecision.RECOVERY_BLOCKED,
                    "ledger_owner_mismatch",
                )
        if reservation is None:
            return self._without_reservation(job, job_id, user_id, job_status, settle is not None, refund is not None)
        if job is None:
            return self._without_job(reservation, settle is not None, refund is not None)
        if reservation.status == ReservationStatus.SETTLED.value:
            return self._already_settled(job, reservation, settle is not None, refund is not None)
        if reservation.status == ReservationStatus.REFUNDED.value:
            return self._already_released(job, reservation, settle is not None, refund is not None)
        if reservation.status != ReservationStatus.ACTIVE.value:
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.RECOVERY_BLOCKED,
                "unknown_hold_status",
            )
        conflict = self._active_conflict(job, reservation, keys)
        if conflict is not None:
            return self._make(
                job.id, reservation.user_id, reservation.status, job.status, RecoveryDecision.RECOVERY_BLOCKED, conflict
            )
        return self._active_job(job, reservation)

    def _without_reservation(
        self,
        job: Job | None,
        job_id: str,
        user_id: str | None,
        job_status: str | None,
        settled: bool,
        released: bool,
    ) -> ReservationRecovery:
        if job is None:
            return self._make(job_id, user_id, None, None, RecoveryDecision.REQUIRES_MANUAL_REVIEW, "job_missing")
        if settled:
            return self._make(job.id, user_id, None, job_status, RecoveryDecision.ALREADY_SETTLED, "already_settled")
        if released:
            return self._make(
                job.id,
                user_id,
                None,
                job_status,
                RecoveryDecision.ALREADY_RELEASED,
                "already_released",
            )
        return self._make(
            job.id,
            user_id,
            None,
            job_status,
            RecoveryDecision.REQUIRES_MANUAL_REVIEW,
            "reservation_missing",
        )

    def _without_job(self, reservation: CreditReservation, settled: bool, released: bool) -> ReservationRecovery:
        if reservation.status == ReservationStatus.SETTLED.value and settled and not released:
            return self._make(
                reservation.job_id,
                reservation.user_id,
                reservation.status,
                None,
                RecoveryDecision.ALREADY_SETTLED,
                "already_settled",
            )
        if reservation.status == ReservationStatus.REFUNDED.value and released and not settled:
            return self._make(
                reservation.job_id,
                reservation.user_id,
                reservation.status,
                None,
                RecoveryDecision.ALREADY_RELEASED,
                "already_released",
            )
        return self._make(
            reservation.job_id,
            reservation.user_id,
            reservation.status,
            None,
            RecoveryDecision.REQUIRES_MANUAL_REVIEW,
            "job_missing",
        )

    def _already_settled(
        self,
        job: Job,
        reservation: CreditReservation,
        settled: bool,
        released: bool,
    ) -> ReservationRecovery:
        if released or not settled or job.status != _SUCCESS:
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.RECOVERY_BLOCKED,
                "settled_hold_conflict",
            )
        return self._make(
            job.id,
            reservation.user_id,
            reservation.status,
            job.status,
            RecoveryDecision.ALREADY_SETTLED,
            "already_settled",
        )

    def _already_released(
        self,
        job: Job,
        reservation: CreditReservation,
        settled: bool,
        released: bool,
    ) -> ReservationRecovery:
        if settled or not released or job.status not in _RELEASE_STATUSES:
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.RECOVERY_BLOCKED,
                "released_hold_conflict",
            )
        return self._make(
            job.id,
            reservation.user_id,
            reservation.status,
            job.status,
            RecoveryDecision.ALREADY_RELEASED,
            "already_released",
        )

    def _active_conflict(self, job: Job, reservation: CreditReservation, keys: dict[str, CreditLedger]) -> str | None:
        job_id = job.id
        if keys.get(f"settle:{job_id}") is not None or keys.get(f"refund:{job_id}") is not None:
            return "active_with_terminal_ledger"
        if keys.get(f"release-settle:{job_id}") is not None:
            return "active_with_terminal_ledger"
        if keys.get(f"reserve:{job_id}") is None:
            return "missing_reserve_marker"
        if reservation.amount <= 0 or job.credits_reserved != reservation.amount or job.credits_settled != 0:
            return "amount_mismatch"
        account = self.session.get(CreditAccount, reservation.user_id)
        if account is None:
            return "wallet_missing"
        if job.status == _SUCCESS and (account.balance < reservation.amount or account.reserved < reservation.amount):
            return "wallet_short"
        if job.status in _RELEASE_STATUSES and account.reserved < reservation.amount:
            return "wallet_short"
        return None

    def _active_job(self, job: Job, reservation: CreditReservation) -> ReservationRecovery:
        if job.status == _SUCCESS:
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.SAFE_TO_SETTLE,
                "job_completed_hold_open",
            )
        if job.status in _RELEASE_STATUSES:
            reason = "job_cancelled_hold_open" if job.status == "cancelled" else "job_failed_hold_open"
            return self._make(
                job.id, reservation.user_id, reservation.status, job.status, RecoveryDecision.SAFE_TO_RELEASE, reason
            )
        if job.status == "queued":
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.REQUIRES_RETRY,
                "job_queued",
            )
        if job.status == "processing":
            return self._processing(job, reservation)
        return self._make(
            job.id,
            reservation.user_id,
            reservation.status,
            job.status,
            RecoveryDecision.REQUIRES_MANUAL_REVIEW,
            "job_status_unknown",
        )

    def _processing(self, job: Job, reservation: CreditReservation) -> ReservationRecovery:
        beat = job.heartbeat_at if job.heartbeat_at is not None else job.started_at
        if beat is None:
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.REQUIRES_MANUAL_REVIEW,
                "processing_without_liveness",
            )
        cutoff = self.heartbeat_fresh_after
        if cutoff is not None and as_utc(beat) < as_utc(cutoff):
            return self._make(
                job.id,
                reservation.user_id,
                reservation.status,
                job.status,
                RecoveryDecision.REQUIRES_RETRY,
                "processing_heartbeat_stale",
            )
        return self._make(
            job.id,
            reservation.user_id,
            reservation.status,
            job.status,
            RecoveryDecision.NO_ACTION_RUNNING,
            "processing_heartbeat_fresh",
        )

    @staticmethod
    def _caller_refused(
        owner: User | None,
        job: Job | None,
        reservation: CreditReservation | None,
        decision: ReservationRecovery,
    ) -> ReservationRecovery | None:
        if owner is None:
            return None
        parties: list[str] = []
        if job is not None:
            parties.append(job.user_id)
        if reservation is not None:
            parties.append(reservation.user_id)
        if not parties or all(party == owner.id for party in parties):
            return None
        return ReservationRecovery(
            job_id=decision.job_id,
            user_id=owner.id,
            reservation_status=None,
            job_status=None,
            decision=RecoveryDecision.RECOVERY_BLOCKED,
            reason="caller_mismatch",
        )

    def _ledger(self, job_id: str) -> dict[str, CreditLedger]:
        if not job_id:
            return {}
        names = (
            f"reserve:{job_id}",
            f"settle:{job_id}",
            f"refund:{job_id}",
            f"release-settle:{job_id}",
        )
        rows = self.session.scalars(select(CreditLedger).where(CreditLedger.idempotency_key.in_(names)))
        return {row.idempotency_key: row for row in rows}

    @staticmethod
    def _make(
        job_id: str,
        user_id: str | None,
        reservation_status: str | None,
        job_status: str | None,
        decision: RecoveryDecision,
        reason: str,
    ) -> ReservationRecovery:
        return ReservationRecovery(
            job_id=job_id,
            user_id=user_id,
            reservation_status=reservation_status,
            job_status=job_status,
            decision=decision,
            reason=reason,
        )

    @staticmethod
    def _blocked(decision: ReservationRecovery, reason: str) -> ReservationRecovery:
        return ReservationRecovery(
            job_id=decision.job_id,
            user_id=decision.user_id,
            reservation_status=decision.reservation_status,
            job_status=decision.job_status,
            decision=RecoveryDecision.RECOVERY_BLOCKED,
            reason=reason,
        )

    @staticmethod
    def _log(result: ReservationRecovery) -> None:
        notable = result.applied or result.decision in {
            RecoveryDecision.RECOVERY_BLOCKED,
            RecoveryDecision.REQUIRES_MANUAL_REVIEW,
        }
        logger.log(
            logging.INFO if notable else logging.DEBUG,
            "reservation_recovery job_id=%s decision=%s reason=%s applied=%s",
            result.job_id,
            result.decision.value,
            result.reason,
            result.applied,
        )
