"""Read-only financial consistency for one tenant.

Authoritative amounts, from the credit service that posts them:

- Spending uses the wallet. Available credits are ``balance - reserved``.
- Signed ledger amounts explain ``balance``. ``grant`` is zero or positive and
  increases balance. ``settle`` is zero or negative and decreases balance.
  ``reserve``, ``release_reserve``, and ``refund_reserve`` are markers with
  amount 0. They do not change balance.
- Active reservation amounts explain ``reserved``. Settled and refunded rows
  do not. A deleted job can leave its reservation row behind, because
  ``job_id`` is not a foreign key.
- A completed or refunded job from before per-job reservations can have
  ledger rows and no ``credit_reservations`` row. That history is consistent
  when a settle or refund marker is present. An open ``reserve`` marker with
  no reservation row is not history of that kind.

This module only reads. It does not grant, reserve, settle, refund, or repair.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from docuflow.billing.domain import LedgerEntryType, ReservationStatus
from docuflow.models import CreditAccount, CreditLedger, CreditReservation, User

_TERMINAL_MARKER_TYPES = frozenset({LedgerEntryType.SETTLE.value, LedgerEntryType.REFUND_RESERVE.value})
_JOB_ENTRY_TYPES = (
    LedgerEntryType.RESERVE,
    LedgerEntryType.SETTLE,
    LedgerEntryType.RELEASE_RESERVE,
    LedgerEntryType.REFUND_RESERVE,
)
_KNOWN_STATUSES = frozenset(status.value for status in ReservationStatus)


class DiscrepancyKind(StrEnum):
    """Classification of one detected financial inconsistency."""

    BALANCE_MISMATCH = "BALANCE_MISMATCH"
    MISSING_LEDGER_REFERENCE = "MISSING_LEDGER_REFERENCE"
    DUPLICATE_LEDGER_REFERENCE = "DUPLICATE_LEDGER_REFERENCE"
    ORPHAN_RESERVATION = "ORPHAN_RESERVATION"
    INVALID_RESERVATION_STATE = "INVALID_RESERVATION_STATE"
    UNRECONCILED_FINANCIAL_OPERATION = "UNRECONCILED_FINANCIAL_OPERATION"


@dataclass(frozen=True, slots=True)
class FinancialDiscrepancy:
    """One finding for the tenant being reconciled. It carries no other tenant's amounts."""

    kind: DiscrepancyKind
    code: str
    job_id: str | None = None


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Wallet, ledger, and reservation comparison for one user."""

    user_id: str
    wallet_present: bool
    balance: int
    reserved: int
    available: int
    ledger_total: int
    active_hold_total: int
    entry_count: int
    reservation_count: int
    discrepancies: tuple[FinancialDiscrepancy, ...]

    @property
    def consistent(self) -> bool:
        return not self.discrepancies

    def kinds(self) -> frozenset[DiscrepancyKind]:
        return frozenset(item.kind for item in self.discrepancies)


class CreditReconciliation:
    """Compare one tenant's wallet, ledger, and reservations without writing."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def reconcile(self, owner: User) -> ReconciliationReport:
        user_id = owner.id
        account = self.session.get(CreditAccount, user_id)
        entries = list(self.session.scalars(select(CreditLedger).where(CreditLedger.user_id == user_id)))
        reservations = list(self.session.scalars(select(CreditReservation).where(CreditReservation.user_id == user_id)))
        return evaluate_financial_consistency(
            user_id=user_id,
            account=account,
            entries=entries,
            reservations=reservations,
            foreign_job_ids=self._foreign_job_ids(user_id, entries),
        )

    def _foreign_job_ids(self, user_id: str, entries: list[CreditLedger]) -> frozenset[str]:
        job_ids = [entry.job_id for entry in entries if entry.job_id is not None]
        if not job_ids:
            return frozenset()
        found = self.session.scalars(
            select(CreditReservation.job_id).where(
                CreditReservation.job_id.in_(job_ids),
                CreditReservation.user_id != user_id,
            )
        )
        return frozenset(found)


def evaluate_financial_consistency(
    *,
    user_id: str,
    account: CreditAccount | None,
    entries: list[CreditLedger],
    reservations: list[CreditReservation],
    foreign_job_ids: frozenset[str],
) -> ReconciliationReport:
    """Apply the invariants to rows already limited to one tenant."""
    own_entries = [entry for entry in entries if entry.user_id == user_id]
    own_reservations = [row for row in reservations if row.user_id == user_id]
    ledger_total = sum(entry.amount for entry in own_entries)
    active_hold_total = sum(row.amount for row in own_reservations if row.status == ReservationStatus.ACTIVE.value)
    balance = account.balance if account is not None else 0
    reserved = account.reserved if account is not None else 0
    findings: list[FinancialDiscrepancy] = []

    if account is not None and (balance < 0 or reserved < 0 or reserved > balance):
        findings.append(FinancialDiscrepancy(DiscrepancyKind.BALANCE_MISMATCH, "wallet_constraint"))
    if account is None and ledger_total != 0:
        findings.append(FinancialDiscrepancy(DiscrepancyKind.BALANCE_MISMATCH, "balance_mismatch"))
    if account is not None and balance != ledger_total:
        findings.append(FinancialDiscrepancy(DiscrepancyKind.BALANCE_MISMATCH, "balance_mismatch"))
    if account is not None and reserved != active_hold_total:
        findings.append(
            FinancialDiscrepancy(DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION, "reserved_hold_mismatch")
        )

    by_job: dict[str, list[CreditLedger]] = defaultdict(list)
    for entry in own_entries:
        if entry.job_id is not None:
            by_job[entry.job_id].append(entry)
    reservations_by_job = {row.job_id: row for row in own_reservations}

    for job_id, job_entries in by_job.items():
        for entry_type in _JOB_ENTRY_TYPES:
            matches = [entry for entry in job_entries if entry.entry_type == entry_type.value]
            if len(matches) > 1:
                findings.append(
                    FinancialDiscrepancy(
                        DiscrepancyKind.DUPLICATE_LEDGER_REFERENCE,
                        f"duplicate_ledger:{entry_type.value}",
                        job_id,
                    )
                )

    findings.extend(_duplicate_monthly_grants(user_id, own_entries))

    for reservation in own_reservations:
        findings.extend(_reservation_findings(reservation, by_job.get(reservation.job_id, []), account is not None))

    for job_id, job_entries in by_job.items():
        if job_id in reservations_by_job:
            continue
        if job_id in foreign_job_ids:
            findings.append(
                FinancialDiscrepancy(
                    DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION,
                    "foreign_reservation",
                    job_id,
                )
            )
            continue
        entry_types = {entry.entry_type for entry in job_entries}
        if entry_types & _TERMINAL_MARKER_TYPES:
            continue
        if LedgerEntryType.RESERVE.value in entry_types:
            findings.append(
                FinancialDiscrepancy(
                    DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION,
                    "open_hold_without_reservation",
                    job_id,
                )
            )
        elif LedgerEntryType.RELEASE_RESERVE.value in entry_types:
            findings.append(
                FinancialDiscrepancy(
                    DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION,
                    "release_without_reservation",
                    job_id,
                )
            )

    ordered = tuple(sorted(findings, key=lambda item: (item.kind.value, item.code, item.job_id or "")))
    return ReconciliationReport(
        user_id=user_id,
        wallet_present=account is not None,
        balance=balance,
        reserved=reserved,
        available=balance - reserved,
        ledger_total=ledger_total,
        active_hold_total=active_hold_total,
        entry_count=len(own_entries),
        reservation_count=len(own_reservations),
        discrepancies=ordered,
    )


def _reservation_findings(
    reservation: CreditReservation,
    job_entries: list[CreditLedger],
    wallet_present: bool,
) -> list[FinancialDiscrepancy]:
    job_id = reservation.job_id
    if not wallet_present:
        return [FinancialDiscrepancy(DiscrepancyKind.ORPHAN_RESERVATION, "orphan_reservation_without_wallet", job_id)]
    if reservation.status not in _KNOWN_STATUSES:
        return [FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "invalid_status", job_id)]

    reserve_rows = _of_type(job_entries, LedgerEntryType.RESERVE)
    settle_rows = _of_type(job_entries, LedgerEntryType.SETTLE)
    release_rows = _of_type(job_entries, LedgerEntryType.RELEASE_RESERVE)
    refund_rows = _of_type(job_entries, LedgerEntryType.REFUND_RESERVE)
    findings: list[FinancialDiscrepancy] = []

    if reservation.status == ReservationStatus.ACTIVE.value:
        if reservation.amount <= 0 or reservation.settled_amount != 0:
            findings.append(
                FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "invalid_active_hold", job_id)
            )
        if settle_rows or refund_rows:
            findings.append(
                FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "active_with_terminal_ledger", job_id)
            )
        if not job_entries:
            findings.append(FinancialDiscrepancy(DiscrepancyKind.ORPHAN_RESERVATION, "orphan_reservation", job_id))
        elif not reserve_rows:
            findings.append(_missing(LedgerEntryType.RESERVE, job_id))
        return findings

    if reservation.status == ReservationStatus.SETTLED.value:
        if reservation.settled_amount != reservation.amount:
            findings.append(FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "settled_amount", job_id))
        if refund_rows:
            findings.append(
                FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "settled_and_refunded", job_id)
            )
        if not settle_rows:
            findings.append(_missing(LedgerEntryType.SETTLE, job_id))
        elif len(settle_rows) == 1 and settle_rows[0].amount != -reservation.settled_amount:
            findings.append(
                FinancialDiscrepancy(
                    DiscrepancyKind.UNRECONCILED_FINANCIAL_OPERATION,
                    "settlement_amount_mismatch",
                    job_id,
                )
            )
        if reservation.amount > 0 and not reserve_rows:
            findings.append(_missing(LedgerEntryType.RESERVE, job_id))
        if reservation.settled_amount > 0 and not release_rows:
            findings.append(_missing(LedgerEntryType.RELEASE_RESERVE, job_id))
        return findings

    if settle_rows:
        findings.append(FinancialDiscrepancy(DiscrepancyKind.INVALID_RESERVATION_STATE, "refunded_and_settled", job_id))
    if not refund_rows:
        if not job_entries:
            findings.append(FinancialDiscrepancy(DiscrepancyKind.ORPHAN_RESERVATION, "orphan_reservation", job_id))
        else:
            findings.append(_missing(LedgerEntryType.REFUND_RESERVE, job_id))
    if reservation.amount > 0 and not reserve_rows:
        findings.append(_missing(LedgerEntryType.RESERVE, job_id))
    return findings


def _duplicate_monthly_grants(user_id: str, entries: list[CreditLedger]) -> list[FinancialDiscrepancy]:
    prefix = f"grant:{user_id}:"
    months: dict[str, int] = defaultdict(int)
    for entry in entries:
        if entry.entry_type != LedgerEntryType.GRANT.value or not entry.idempotency_key.startswith(prefix):
            continue
        rest = entry.idempotency_key[len(prefix) :]
        if len(rest) < 7 or rest[4] != "-" or not rest[:4].isdigit() or not rest[5:7].isdigit():
            continue
        if len(rest) == 7 or (len(rest) > 7 and rest[7] == "-"):
            months[rest[:7]] += 1
    return [
        FinancialDiscrepancy(DiscrepancyKind.DUPLICATE_LEDGER_REFERENCE, f"duplicate_monthly_grant:{month}")
        for month, count in months.items()
        if count > 1
    ]


def _of_type(entries: list[CreditLedger], entry_type: LedgerEntryType) -> list[CreditLedger]:
    return [entry for entry in entries if entry.entry_type == entry_type.value]


def _missing(entry_type: LedgerEntryType, job_id: str) -> FinancialDiscrepancy:
    return FinancialDiscrepancy(
        DiscrepancyKind.MISSING_LEDGER_REFERENCE,
        f"missing_ledger:{entry_type.value}",
        job_id,
    )
