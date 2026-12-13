"""Tenant credit wallets and append-only ledger rows.

The service opens a wallet at zero and records ledger entries. It does not
reserve credits, settle a job, refund a reservation, or charge an operation.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docuflow.billing.domain import LedgerConsistency, LedgerEntryDraft, validate_wallet_counts
from docuflow.exceptions import ConflictError, NotFoundError
from docuflow.models import CreditAccount, CreditLedger, User


class CreditWalletService:
    """Open a tenant wallet and append ledger entries in the caller's transaction."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_wallet(self, owner: User) -> CreditAccount:
        """Open a zero wallet for this tenant, or return the wallet that already exists.

        A second call does not reset the balance, reservation, or period counts.
        """
        existing = self.session.get(CreditAccount, owner.id)
        if existing is not None:
            return existing
        balance, reserved, allowance, used, version = validate_wallet_counts(
            balance=0,
            reserved=0,
            period_allowance=0,
            period_used=0,
            version=1,
        )
        insert_credit_account(
            self.session,
            user_id=owner.id,
            balance=balance,
            reserved=reserved,
            period_allowance=allowance,
            period_used=used,
            version=version,
            period_start=datetime.now(UTC),
        )
        created = self.session.get(CreditAccount, owner.id)
        if created is None:
            raise ConflictError("Credit wallet could not be opened.")
        return created

    def get_wallet(self, owner: User) -> CreditAccount:
        account = self.session.get(CreditAccount, owner.id)
        if account is None:
            raise NotFoundError("Credit wallet not found.")
        return account

    def append_entry(self, owner: User, draft: LedgerEntryDraft) -> CreditLedger:
        """Insert one ledger row owned by this tenant.

        The same transaction identifier returns the original row. A different
        payload for that identifier is rejected and the original row is left
        unchanged. The wallet balance is not posted here.
        """
        self.get_wallet(owner)
        existing = self._entry_for_key(draft.idempotency_key)
        if existing is not None:
            self._require_same_entry(owner, existing, draft)
            return existing
        entry = CreditLedger(
            user_id=owner.id,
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

    def entries_for(self, owner: User) -> list[CreditLedger]:
        self.get_wallet(owner)
        rows = self.session.scalars(
            select(CreditLedger).where(CreditLedger.user_id == owner.id).order_by(CreditLedger.created_at.asc())
        )
        return list(rows)

    def consistency(self, owner: User) -> LedgerConsistency:
        """Compare this tenant's wallet with the sum of this tenant's ledger amounts."""
        account = self.get_wallet(owner)
        total = self.session.scalar(
            select(func.coalesce(func.sum(CreditLedger.amount), 0)).where(CreditLedger.user_id == owner.id)
        )
        count = self.session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.user_id == owner.id)
        )
        balance, reserved, _, _, _ = validate_wallet_counts(
            balance=account.balance,
            reserved=account.reserved,
            period_allowance=account.period_allowance,
            period_used=account.period_used,
            version=account.version,
        )
        return LedgerConsistency(
            user_id=owner.id,
            balance=balance,
            reserved=reserved,
            available=balance - reserved,
            ledger_total=int(total or 0),
            entry_count=int(count or 0),
        )

    def _entry_for_key(self, idempotency_key: str) -> CreditLedger | None:
        return self.session.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == idempotency_key))

    def _require_same_entry(self, owner: User, existing: CreditLedger, draft: LedgerEntryDraft) -> None:
        same = (
            existing.user_id == owner.id
            and existing.amount == draft.amount
            and existing.entry_type == draft.entry_type.value
            and existing.description == draft.description
            and existing.job_id == draft.job_id
            and existing.payment_id == draft.payment_id
        )
        if not same:
            raise ConflictError("Ledger transaction identifier is already used.")


def insert_credit_account(
    session: Session,
    *,
    user_id: str,
    balance: int,
    reserved: int,
    period_allowance: int,
    period_used: int,
    version: int,
    period_start: datetime,
) -> None:
    """Insert one wallet row. A concurrent insert for the same tenant does nothing."""
    checked_balance, checked_reserved, checked_allowance, checked_used, checked_version = validate_wallet_counts(
        balance=balance,
        reserved=reserved,
        period_allowance=period_allowance,
        period_used=period_used,
        version=version,
    )
    values = {
        "user_id": user_id,
        "balance": checked_balance,
        "reserved": checked_reserved,
        "period_allowance": checked_allowance,
        "period_used": checked_used,
        "version": checked_version,
        "period_start": period_start,
        "created_at": datetime.now(UTC),
    }
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""
    if dialect_name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        session.execute(pg_insert(CreditAccount).values(**values).on_conflict_do_nothing(index_elements=["user_id"]))
        return
    if dialect_name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        session.execute(
            sqlite_insert(CreditAccount).values(**values).on_conflict_do_nothing(index_elements=["user_id"])
        )
        return
    raise ConflictError("Credit wallets require PostgreSQL or SQLite.")
