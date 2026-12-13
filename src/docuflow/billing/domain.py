"""Credit wallet and ledger rules.

Amounts are whole credits. This module checks those rules and does not reserve,
settle, refund, or price an operation.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from docuflow.exceptions import ValidationError

_IDEMPOTENCY_KEY_MAX = 120
_DESCRIPTION_MAX = 255
_JOB_ID_MAX = 32
_PAYMENT_ID_MAX = 64


class LedgerEntryType(StrEnum):
    """Stored ledger entry types. Additions and deductions keep their existing names."""

    GRANT = "grant"
    SETTLE = "settle"
    RESERVE = "reserve"
    RELEASE_RESERVE = "release_reserve"
    REFUND_RESERVE = "refund_reserve"


class ReservationStatus(StrEnum):
    """One job's credit hold. The aggregate wallet reserved count is the sum of active holds."""

    ACTIVE = "active"
    SETTLED = "settled"
    REFUNDED = "refunded"


ADDITION_ENTRY_TYPES = frozenset({LedgerEntryType.GRANT})
DEDUCTION_ENTRY_TYPES = frozenset({LedgerEntryType.SETTLE})
MARKER_ENTRY_TYPES = frozenset(
    {
        LedgerEntryType.RESERVE,
        LedgerEntryType.RELEASE_RESERVE,
        LedgerEntryType.REFUND_RESERVE,
    }
)


def _sql_values(entry_types: frozenset[LedgerEntryType] | frozenset[ReservationStatus]) -> str:
    ordered = tuple(sorted((item.value for item in entry_types), key=str))
    return ", ".join(f"'{value}'" for value in ordered)


RESERVATION_STATUS_SQL = f"status IN ({_sql_values(frozenset(ReservationStatus))})"
LEDGER_ENTRY_TYPE_SQL = f"entry_type IN ({_sql_values(frozenset(LedgerEntryType))})"
LEDGER_AMOUNT_SQL = (
    f"(entry_type = '{LedgerEntryType.GRANT.value}' AND amount >= 0) "
    f"OR (entry_type = '{LedgerEntryType.SETTLE.value}' AND amount <= 0) "
    f"OR (entry_type IN ({_sql_values(MARKER_ENTRY_TYPES)}) AND amount = 0)"
)


def require_credit_integer(value: object, *, field: str) -> int:
    """Reject floats, booleans, and every other non-integer credit count."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer credit count.")
    return value


def validate_wallet_counts(
    *,
    balance: object,
    reserved: object,
    period_allowance: object,
    period_used: object,
    version: object,
) -> tuple[int, int, int, int, int]:
    """Return wallet counts that can be stored without a negative available balance."""
    checked_balance = require_credit_integer(balance, field="Wallet balance")
    checked_reserved = require_credit_integer(reserved, field="Reserved credits")
    checked_allowance = require_credit_integer(period_allowance, field="Period allowance")
    checked_used = require_credit_integer(period_used, field="Period usage")
    checked_version = require_credit_integer(version, field="Wallet version")
    if checked_balance < 0:
        raise ValidationError("Wallet balance cannot be negative.")
    if checked_reserved < 0:
        raise ValidationError("Reserved credits cannot be negative.")
    if checked_reserved > checked_balance:
        raise ValidationError("Reserved credits cannot exceed the wallet balance.")
    if checked_allowance < 0 or checked_used < 0:
        raise ValidationError("Period credit counts cannot be negative.")
    if checked_version < 1:
        raise ValidationError("Wallet version must be at least 1.")
    return checked_balance, checked_reserved, checked_allowance, checked_used, checked_version


def month_grant_key(user_id: str, period_start: datetime) -> str:
    """Idempotency key for one tenant's allowance in one calendar month."""
    if not isinstance(user_id, str) or user_id.strip() == "" or user_id != user_id.strip():
        raise ValidationError("Wallet owner reference is invalid.")
    return f"grant:{user_id}:{period_start.strftime('%Y-%m')}"


def admin_grant_idempotency_key(*, admin_id: str, user_id: str, reason: str, amount: int) -> str:
    """Tenant-qualified admin grant key that always fits the ledger key column."""
    checked_amount = require_credit_integer(amount, field="Grant amount")
    if checked_amount <= 0:
        raise ValidationError("Grant amount must be positive.")
    for label, value in (("Administrator reference", admin_id), ("Wallet owner reference", user_id)):
        if not isinstance(value, str) or value.strip() == "" or value != value.strip():
            raise ValidationError(f"{label} is invalid.")
    if not isinstance(reason, str) or reason.strip() == "":
        raise ValidationError("Grant reason is required.")
    payload = f"{admin_id}\n{user_id}\n{reason}\n{checked_amount}"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    key = f"admin-grant:{user_id}:{digest[:40]}"
    if len(key) > _IDEMPOTENCY_KEY_MAX:
        raise ValidationError("Ledger transaction identifier is too long.")
    return key


def available_credits(balance: int, reserved: int) -> int:
    checked_balance, checked_reserved, _, _, _ = validate_wallet_counts(
        balance=balance,
        reserved=reserved,
        period_allowance=0,
        period_used=0,
        version=1,
    )
    return checked_balance - checked_reserved


@dataclass(frozen=True, slots=True)
class LedgerEntryDraft:
    """One append-only ledger entry after its amount and reference have been checked."""

    entry_type: LedgerEntryType
    amount: int
    idempotency_key: str
    description: str
    job_id: str | None = None
    payment_id: str | None = None

    def __post_init__(self) -> None:
        entry_type = _parse_entry_type(self.entry_type)
        amount = require_credit_integer(self.amount, field="Ledger amount")
        _require_amount_sign(entry_type, amount)
        object.__setattr__(self, "entry_type", entry_type)
        object.__setattr__(self, "amount", amount)
        object.__setattr__(self, "idempotency_key", _require_idempotency_key(self.idempotency_key))
        object.__setattr__(self, "description", _require_description(self.description))
        object.__setattr__(self, "job_id", _optional_reference(self.job_id, field="Job reference", limit=_JOB_ID_MAX))
        object.__setattr__(
            self,
            "payment_id",
            _optional_reference(self.payment_id, field="Payment reference", limit=_PAYMENT_ID_MAX),
        )


@dataclass(frozen=True, slots=True)
class LedgerConsistency:
    """Wallet balance compared with the sum of that tenant's ledger amounts."""

    user_id: str
    balance: int
    reserved: int
    available: int
    ledger_total: int
    entry_count: int

    @property
    def balanced(self) -> bool:
        return (
            self.balance == self.ledger_total
            and self.available == self.balance - self.reserved
            and self.balance >= 0
            and 0 <= self.reserved <= self.balance
        )


def _parse_entry_type(value: object) -> LedgerEntryType:
    if isinstance(value, LedgerEntryType):
        return value
    if isinstance(value, str):
        try:
            return LedgerEntryType(value)
        except ValueError:
            raise ValidationError("Unknown credit ledger entry type.") from None
    raise ValidationError("Unknown credit ledger entry type.")


def _require_amount_sign(entry_type: LedgerEntryType, amount: int) -> None:
    if entry_type in ADDITION_ENTRY_TYPES and amount < 0:
        raise ValidationError("A credit addition cannot be negative.")
    if entry_type in DEDUCTION_ENTRY_TYPES and amount > 0:
        raise ValidationError("A credit deduction cannot be positive.")
    if entry_type in MARKER_ENTRY_TYPES and amount != 0:
        raise ValidationError("A reservation marker must have a zero amount.")


def _require_idempotency_key(value: object) -> str:
    if not isinstance(value, str) or value.strip() == "" or value != value.strip():
        raise ValidationError("Ledger transaction identifier is required.")
    if len(value) > _IDEMPOTENCY_KEY_MAX:
        raise ValidationError("Ledger transaction identifier is too long.")
    return value


def _require_description(value: object) -> str:
    if not isinstance(value, str):
        raise ValidationError("Ledger description is required.")
    if len(value) > _DESCRIPTION_MAX:
        raise ValidationError("Ledger description is too long.")
    return value


def require_job_reference(value: object) -> str:
    """Return a job id that can be stored on a ledger row or reservation."""
    checked = _optional_reference(value, field="Job reference", limit=_JOB_ID_MAX)
    if checked is None:
        raise ValidationError("Job reference is required.")
    return checked


def _optional_reference(value: object, *, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value.strip() == "" or value != value.strip():
        raise ValidationError(f"{field} is invalid.")
    if len(value) > limit:
        raise ValidationError(f"{field} is too long.")
    return value
