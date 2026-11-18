from __future__ import annotations

import logging

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from docuflow.billing.plans import DEFAULT_OPERATION_COSTS, DEFAULT_PLANS, PlanSeed
from docuflow.models import OperationCost, Plan, User
from docuflow.security.passwords import hash_password

logger = logging.getLogger("docuflow.seed")

OPERATOR_ADMIN_EMAILS = frozenset({"mufeas@gmail.com"})
OPERATOR_ADMIN_DOMAINS = frozenset({"megacyberintelligence.com"})

# Catalog-only seed policy. User.plan_slug, credit accounts, and ledger rows are never
# written here. Plan limits may stay the same or increase; they never shrink.
# Feature flags are merged so a True entitlement cannot be flipped off by startup.


def seed_reference_data(session: Session) -> None:
    for item in DEFAULT_PLANS:
        existing = session.get(Plan, item["slug"])
        if existing is None:
            session.add(Plan(**item))
        else:
            _apply_safe_plan_update(existing, item)
    for operation, credits in DEFAULT_OPERATION_COSTS.items():
        if session.get(OperationCost, operation) is None:
            session.add(OperationCost(operation=operation, credits=credits, description=operation.replace("_", " ")))
    session.commit()


def _apply_safe_plan_update(existing: Plan, item: PlanSeed) -> None:
    existing.name = str(item["name"])
    existing.is_public = bool(item["is_public"])
    existing.monthly_credits = max(int(existing.monthly_credits), int(item["monthly_credits"]))
    existing.max_file_bytes = max(int(existing.max_file_bytes), int(item["max_file_bytes"]))
    existing.max_pages = max(int(existing.max_pages), int(item["max_pages"]))
    existing.max_ai_requests_per_day = max(int(existing.max_ai_requests_per_day), int(item["max_ai_requests_per_day"]))
    merged = dict(existing.features or {})
    for key, value in dict(item["features"]).items():
        if key not in merged:
            merged[key] = value
        elif value is True:
            merged[key] = True
    existing.features = merged


def ensure_operator_admins(session: Session) -> list[str]:
    """Promote named operator accounts to admin if they already exist.

    Does not create users or change passwords. Other accounts are left unchanged.
    """
    clauses: list[ColumnElement[bool]] = []
    if OPERATOR_ADMIN_EMAILS:
        clauses.append(User.email.in_(sorted(OPERATOR_ADMIN_EMAILS)))
    for domain in sorted(OPERATOR_ADMIN_DOMAINS):
        clauses.append(User.email.like(f"%@{domain}"))
    if not clauses:
        return []
    users = list(session.scalars(select(User).where(or_(*clauses), User.deleted_at.is_(None))))
    promoted: list[str] = []
    for user in users:
        if user.role == "admin":
            continue
        user.role = "admin"
        promoted.append(user.email)
    if promoted:
        session.commit()
        logger.info("operator_admins_promoted emails=%s", ",".join(sorted(promoted)))
    return promoted


def ensure_demo_admin(session: Session) -> None:
    existing = session.scalar(select(User).where(User.email == "admin@docuflow.test"))
    if existing:
        return
    user = User(
        email="admin@docuflow.test",
        password_hash=hash_password("ChangeMeNow!!"),
        name="Administrator",
        role="admin",
        plan_slug="free",
        is_active=True,
    )
    session.add(user)
    session.commit()
