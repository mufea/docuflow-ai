"""Administrator user management on the existing User, session, and audit models.

Block and unblock use ``User.is_active``. Delete sets ``deleted_at`` and does not
remove the row. Credit ledger, top-ups, and subscriptions are left in place.
Document files follow the existing ``DocumentService.delete`` workflow, which
soft-deletes the document and enqueues ``storage_deletions``. Self-service
account deletion still anonymizes the email; admin deletion keeps it so the
account stays identifiable and the address cannot be re-registered.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.models import AuditLog, CreditAccount, SessionToken, User
from docuflow.services.auth import EMAIL_RE, AuthService
from docuflow.services.documents import DocumentService

logger = logging.getLogger("docuflow.admin")

UserStatusFilter = Literal["active", "blocked", "deleted"]
_MAX_PAGE_SIZE = 100


def account_status(user: User) -> str:
    if user.deleted_at is not None:
        return "deleted"
    if not user.is_active:
        return "blocked"
    return "active"


def serialize_admin_user(user: User, account: CreditAccount | None) -> dict[str, object]:
    balance = account.balance if account is not None else None
    reserved = account.reserved if account is not None else None
    available = None if account is None else account.balance - account.reserved
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "plan_slug": user.plan_slug,
        "is_active": user.is_active,
        "status": account_status(user),
        "email_verified": user.email_verified_at is not None,
        "created_at": _iso(user.created_at),
        "deleted_at": _iso(user.deleted_at),
        "credits_balance": balance,
        "credits_reserved": reserved,
        "credits_available": available,
    }


class AdminUserService:
    def __init__(
        self,
        session: Session,
        *,
        documents: DocumentService | None = None,
        auth: AuthService | None = None,
    ) -> None:
        self.session = session
        self.documents = documents
        self.auth = auth

    def list_users(
        self,
        *,
        q: str | None,
        status: UserStatusFilter | None,
        plan: str | None,
        page: int,
        page_size: int,
    ) -> dict[str, object]:
        page = max(page, 1)
        page_size = min(max(page_size, 1), _MAX_PAGE_SIZE)
        clauses = _filters(q=q, status=status, plan=plan)
        count_stmt = select(func.count()).select_from(User)
        if clauses:
            count_stmt = count_stmt.where(*clauses)
        total = self.session.scalar(count_stmt) or 0
        stmt = select(User, CreditAccount).outerjoin(CreditAccount, CreditAccount.user_id == User.id)
        if clauses:
            stmt = stmt.where(*clauses)
        stmt = stmt.order_by(User.created_at.desc(), User.id.desc()).offset((page - 1) * page_size).limit(page_size)
        rows = self.session.execute(stmt).all()
        return {
            "items": [serialize_admin_user(user, account) for user, account in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def get_user(self, user_id: str) -> dict[str, object]:
        user = self._require(user_id)
        account = self.session.get(CreditAccount, user.id)
        return serialize_admin_user(user, account)

    def update_user(
        self,
        admin: User,
        user_id: str,
        *,
        name: str | None,
        email: str | None,
        ip_address: str | None,
    ) -> dict[str, object]:
        user = self._require(user_id)
        if user.deleted_at is not None:
            raise ConflictError("This account has been deleted.")
        changes: dict[str, dict[str, str]] = {}
        verification_token: str | None = None
        if name is not None:
            cleaned = _clean_name(name)
            if cleaned != user.name:
                changes["name"] = {"from": user.name, "to": cleaned}
                user.name = cleaned
        if email is not None:
            normalized = _clean_email(email)
            if normalized != user.email:
                taken = self.session.scalar(select(User.id).where(User.email == normalized, User.id != user.id))
                if taken is not None:
                    raise ConflictError("An account with this email already exists.")
                changes["email"] = {"from": user.email, "to": normalized}
                user.email = normalized
                user.email_verified_at = None
                if self.auth is not None:
                    verification_token = self.auth.store_email_token(user, "verify")
        if not changes:
            return serialize_admin_user(user, self.session.get(CreditAccount, user.id))
        self._audit(
            admin,
            "admin.user.updated",
            user,
            {"changes": changes},
            ip_address,
        )
        self._commit_email_guard()
        if verification_token is not None and self.auth is not None:
            self.auth.send_email_token(user, "verify", verification_token)
        logger.info("admin_user_updated admin_id=%s user_id=%s fields=%s", admin.id, user.id, ",".join(changes))
        return serialize_admin_user(user, self.session.get(CreditAccount, user.id))

    def block_user(self, admin: User, user_id: str, *, ip_address: str | None) -> dict[str, object]:
        user = self._require(user_id)
        if user.deleted_at is not None:
            raise ConflictError("This account has been deleted.")
        if not user.is_active:
            raise ConflictError("This account is already blocked.")
        self._ensure_can_disable(admin, user, action="block")
        previous = user.is_active
        user.is_active = False
        revoked = self._revoke_sessions(user.id)
        self._audit(
            admin,
            "admin.user.blocked",
            user,
            {"is_active": {"from": previous, "to": False}, "sessions_revoked": revoked},
            ip_address,
        )
        self.session.commit()
        logger.info("admin_user_blocked admin_id=%s user_id=%s sessions_revoked=%s", admin.id, user.id, revoked)
        return serialize_admin_user(user, self.session.get(CreditAccount, user.id))

    def unblock_user(self, admin: User, user_id: str, *, ip_address: str | None) -> dict[str, object]:
        user = self._require(user_id)
        if user.deleted_at is not None:
            raise ConflictError("This account has been deleted.")
        if user.is_active:
            raise ConflictError("This account is already active.")
        user.is_active = True
        self._audit(
            admin,
            "admin.user.unblocked",
            user,
            {"is_active": {"from": False, "to": True}},
            ip_address,
        )
        self.session.commit()
        logger.info("admin_user_unblocked admin_id=%s user_id=%s", admin.id, user.id)
        return serialize_admin_user(user, self.session.get(CreditAccount, user.id))

    def delete_user(self, admin: User, user_id: str, *, ip_address: str | None) -> dict[str, object]:
        user = self._require(user_id)
        if user.deleted_at is None:
            self._ensure_can_disable(admin, user, action="delete")
            previous_active = user.is_active
            user.deleted_at = datetime.now(UTC)
            user.is_active = False
            revoked = self._revoke_sessions(user.id)
            self._audit(
                admin,
                "admin.user.deleted",
                user,
                {
                    "is_active": {"from": previous_active, "to": False},
                    "sessions_revoked": revoked,
                },
                ip_address,
            )
            self.session.commit()
            logger.info("admin_user_deleted admin_id=%s user_id=%s sessions_revoked=%s", admin.id, user.id, revoked)
        self._cleanup_documents(user)
        self.session.refresh(user)
        return serialize_admin_user(user, self.session.get(CreditAccount, user.id))

    def _require(self, user_id: str) -> User:
        user = self.session.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found.")
        return user

    def _ensure_can_disable(self, admin: User, user: User, *, action: str) -> None:
        if user.role == "admin" and user.is_active and user.deleted_at is None:
            active_admins = self.session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.role == "admin", User.is_active.is_(True), User.deleted_at.is_(None))
            )
            if (active_admins or 0) <= 1:
                raise ConflictError("The last active administrator cannot be disabled.")
        if user.id == admin.id:
            if action == "delete":
                raise ConflictError("You cannot delete your own account.")
            raise ConflictError("You cannot block your own account.")

    def _revoke_sessions(self, user_id: str) -> int:
        now = datetime.now(UTC)
        tokens = list(
            self.session.scalars(
                select(SessionToken).where(SessionToken.user_id == user_id, SessionToken.revoked_at.is_(None))
            )
        )
        for token in tokens:
            token.revoked_at = now
        return len(tokens)

    def _audit(
        self,
        admin: User,
        action: str,
        user: User,
        metadata: dict[str, object],
        ip_address: str | None,
    ) -> None:
        self.session.add(
            AuditLog(
                user_id=admin.id,
                action=action,
                resource_type="user",
                resource_id=user.id,
                ip_address=ip_address,
                metadata_json=metadata,
            )
        )

    def _commit_email_guard(self) -> None:
        try:
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise ConflictError("An account with this email already exists.") from None

    def _cleanup_documents(self, user: User) -> None:
        if self.documents is None:
            return
        for document in self.documents.list_for_user(user):
            self.documents.delete(user, document.id)


def _filters(*, q: str | None, status: UserStatusFilter | None, plan: str | None) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []
    query = (q or "").strip()
    if query:
        pattern = _contains(query)
        clauses.append(or_(User.email.ilike(pattern, escape="\\"), User.name.ilike(pattern, escape="\\")))
    if status == "active":
        clauses.append(User.is_active.is_(True))
        clauses.append(User.deleted_at.is_(None))
    elif status == "blocked":
        clauses.append(User.is_active.is_(False))
        clauses.append(User.deleted_at.is_(None))
    elif status == "deleted":
        clauses.append(User.deleted_at.is_not(None))
    plan_slug = (plan or "").strip().lower()
    if plan_slug:
        clauses.append(User.plan_slug == plan_slug)
    return clauses


def _contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if len(cleaned) < 2 or len(cleaned) > 120:
        raise ValidationError("Name must be between 2 and 120 characters.")
    return cleaned


def _clean_email(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 320 or not EMAIL_RE.match(normalized):
        raise ValidationError("Enter a valid email address.")
    return normalized


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()
