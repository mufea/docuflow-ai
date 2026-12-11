from __future__ import annotations

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from docuflow.billing.domain import LedgerEntryDraft, LedgerEntryType, require_credit_integer, validate_wallet_counts
from docuflow.billing.plans import DEFAULT_OPERATION_COSTS
from docuflow.billing.wallet import CreditWalletService
from docuflow.db import Base
from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.models import CreditAccount, CreditLedger, User
from docuflow.security.passwords import hash_password


def _session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _foreign_keys(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)()


def _user(session: Session, email: str) -> User:
    user = User(email=email, password_hash=hash_password("super-secret-1"), name="Owner")
    session.add(user)
    session.commit()
    return user


def _grant(amount: int = 5, *, key: str = "grant:opening", description: str = "opening grant") -> LedgerEntryDraft:
    return LedgerEntryDraft(
        entry_type=LedgerEntryType.GRANT,
        amount=amount,
        idempotency_key=key,
        description=description,
    )


def test_wallet_creation_starts_at_zero_and_is_idempotent() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    service = CreditWalletService(session)
    first = service.create_wallet(owner)
    session.commit()
    opened = service.consistency(owner)
    assert opened.balanced is True
    assert opened.ledger_total == 0
    first.balance = 4
    first.reserved = 1
    session.commit()

    second = service.create_wallet(owner)
    session.commit()

    assert second.user_id == owner.id
    assert second.balance == 4
    assert second.reserved == 1
    assert second.available == 3
    assert session.scalar(select(func.count()).select_from(CreditAccount)) == 1
    assert DEFAULT_OPERATION_COSTS["ocr"] == 8
    assert DEFAULT_OPERATION_COSTS["extract_structured"] == 12


def test_wallet_is_owned_by_its_tenant() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    stranger = _user(session, "stranger@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    session.commit()

    assert service.get_wallet(owner).user_id == owner.id
    try:
        service.get_wallet(stranger)
        raise AssertionError("expected missing wallet")
    except NotFoundError:
        pass
    assert service.get_wallet(owner).balance == 0


def test_ledger_entry_is_created_for_the_wallet_owner() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    entry = service.append_entry(owner, _grant())
    session.commit()

    stored = session.get(CreditLedger, entry.id)
    assert stored is not None
    assert stored.user_id == owner.id
    assert stored.amount == 5
    assert stored.entry_type == "grant"
    assert stored.idempotency_key == "grant:opening"


def test_credit_counts_reject_floats_booleans_and_negative_balances() -> None:
    try:
        require_credit_integer(1.5, field="Wallet balance")
        raise AssertionError("expected float rejection")
    except ValidationError:
        pass
    try:
        require_credit_integer(True, field="Wallet balance")
        raise AssertionError("expected boolean rejection")
    except ValidationError:
        pass
    try:
        validate_wallet_counts(balance=-1, reserved=0, period_allowance=0, period_used=0, version=1)
        raise AssertionError("expected negative balance rejection")
    except ValidationError:
        pass
    try:
        validate_wallet_counts(balance=1, reserved=2, period_allowance=0, period_used=0, version=1)
        raise AssertionError("expected reserved overflow rejection")
    except ValidationError:
        pass
    try:
        LedgerEntryDraft(entry_type="settle", amount=3, idempotency_key="settle:1", description="bad sign")
        raise AssertionError("expected positive deduction rejection")
    except ValidationError:
        pass


def test_database_rejects_a_negative_wallet_balance() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    account = CreditWalletService(session).create_wallet(owner)
    session.commit()
    account.balance = -1
    try:
        session.commit()
        raise AssertionError("expected balance constraint")
    except IntegrityError:
        session.rollback()
    session.expire_all()
    stored = session.get(CreditAccount, owner.id)
    assert stored is not None
    assert stored.balance == 0


def test_duplicate_transaction_identifier_does_not_change_the_entry() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    stranger = _user(session, "stranger@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    service.create_wallet(stranger)
    original = service.append_entry(owner, _grant())
    session.commit()
    replay = service.append_entry(owner, _grant())
    assert replay.id == original.id

    try:
        service.append_entry(owner, _grant(amount=9, description="replacement"))
        raise AssertionError("expected duplicate identifier")
    except ConflictError:
        session.rollback()
    try:
        service.append_entry(stranger, _grant())
        raise AssertionError("expected cross-tenant duplicate identifier")
    except ConflictError:
        session.rollback()

    session.add(
        CreditLedger(
            user_id=owner.id,
            amount=5,
            entry_type="grant",
            description="opening grant",
            idempotency_key="grant:opening",
        )
    )
    try:
        session.commit()
        raise AssertionError("expected unique transaction identifier")
    except IntegrityError:
        session.rollback()

    session.expire_all()
    stored = session.get(CreditLedger, original.id)
    assert stored is not None
    assert stored.amount == 5
    assert stored.description == "opening grant"
    assert stored.user_id == owner.id
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 1


def test_ledger_entries_stay_inside_the_tenant() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    stranger = _user(session, "stranger@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    service.create_wallet(stranger)
    service.append_entry(owner, _grant(key="grant:owner"))
    service.append_entry(stranger, _grant(amount=7, key="grant:stranger", description="other"))
    session.commit()

    owner_keys = [row.idempotency_key for row in service.entries_for(owner)]
    assert owner_keys == ["grant:owner"]
    assert service.consistency(owner).ledger_total == 5
    assert service.consistency(stranger).ledger_total == 7


def test_missing_tenant_cannot_own_a_wallet_or_ledger_row() -> None:
    session = _session()
    session.add(CreditAccount(user_id="missing-user", balance=0, reserved=0))
    try:
        session.commit()
        raise AssertionError("expected wallet foreign key")
    except IntegrityError:
        session.rollback()
    session.add(
        CreditLedger(
            user_id="missing-user",
            amount=1,
            entry_type="grant",
            description="orphan",
            idempotency_key="grant:missing",
        )
    )
    try:
        session.commit()
        raise AssertionError("expected ledger foreign key")
    except IntegrityError:
        session.rollback()
    assert session.scalar(select(func.count()).select_from(CreditAccount)) == 0
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 0


def test_uncommitted_wallet_and_ledger_roll_back_together() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    service.append_entry(owner, _grant())
    session.rollback()

    assert session.scalar(select(func.count()).select_from(CreditAccount)) == 0
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 0
    try:
        service.get_wallet(owner)
        raise AssertionError("expected rolled back wallet")
    except NotFoundError:
        pass


def test_ledger_consistency_detects_an_unposted_entry() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    service = CreditWalletService(session)
    account = service.create_wallet(owner)
    opened = service.consistency(owner)
    assert opened.balanced is True
    assert opened.entry_count == 0

    service.append_entry(owner, _grant())
    drifted = service.consistency(owner)
    assert drifted.balanced is False
    assert drifted.balance == 0
    assert drifted.ledger_total == 5

    account.balance = 5
    posted = service.consistency(owner)
    assert posted.balanced is True
    assert posted.available == 5


def test_ledger_entries_cannot_be_modified_or_deleted() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    service = CreditWalletService(session)
    service.create_wallet(owner)
    entry = service.append_entry(owner, _grant())
    session.commit()
    entry.description = "rewritten"
    try:
        session.commit()
        raise AssertionError("expected append-only update rejection")
    except ConflictError:
        session.rollback()
    session.expire_all()
    stored = session.get(CreditLedger, entry.id)
    assert stored is not None
    assert stored.description == "opening grant"
    session.delete(stored)
    try:
        session.commit()
        raise AssertionError("expected append-only delete rejection")
    except ConflictError:
        session.rollback()
    session.expire_all()
    assert session.get(CreditLedger, entry.id) is not None


def test_append_requires_a_wallet() -> None:
    session = _session()
    owner = _user(session, "owner@example.com")
    try:
        CreditWalletService(session).append_entry(owner, _grant())
        raise AssertionError("expected missing wallet")
    except NotFoundError:
        pass
    assert session.scalar(select(func.count()).select_from(CreditLedger)) == 0
