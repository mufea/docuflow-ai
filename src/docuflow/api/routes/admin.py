from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from docuflow.api.deps import get_db, require_admin, require_admin_csrf
from docuflow.api.schemas import PaymentSettingsUpdate, TopupReviewRequest
from docuflow.billing.ledger import CreditService
from docuflow.billing.topups import TopupService
from docuflow.models import Job, OperationCost, Plan, User

router = APIRouter(prefix="/v1/admin", tags=["admin"])


class CreditAdjust(BaseModel):
    email: str
    amount: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=200)


class CostUpdate(BaseModel):
    operation: str
    credits: int = Field(ge=0)


@router.get("/overview")
def overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    users = db.scalar(select(func.count()).select_from(User)) or 0
    jobs = db.scalar(select(func.count()).select_from(Job)) or 0
    failed = db.scalar(select(func.count()).select_from(Job).where(Job.status == "failed")) or 0
    return {"users": users, "jobs": jobs, "failed_jobs": failed, "admin": admin.email}


@router.get("/users")
def users(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(User).order_by(User.created_at.desc()).limit(200))
    return [
        {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "plan_slug": user.plan_slug,
            "is_active": user.is_active,
        }
        for user in rows
    ]


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _serialize_admin_job(job: Job) -> dict:
    return {
        "id": job.id,
        "user_id": job.user_id,
        "user_email": job.owner.email if job.owner is not None else None,
        "operation": job.operation,
        "status": job.status,
        "error_code": job.error_code,
        "created_at": _iso(job.created_at),
    }


@router.get("/jobs")
def jobs(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    total = db.scalar(select(func.count()).select_from(Job)) or 0
    rows = db.scalars(
        select(Job)
        .options(joinedload(Job.owner))
        .order_by(Job.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique()
    return {
        "items": [_serialize_admin_job(job) for job in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/credits")
def grant_credits(payload: CreditAdjust, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        from docuflow.exceptions import NotFoundError

        raise NotFoundError("User not found.")
    CreditService(db).grant(
        user,
        payload.amount,
        reason=f"admin:{admin.id}:{payload.reason}",
        idempotency_key=f"admin-grant:{admin.id}:{user.id}:{payload.reason}:{payload.amount}",
    )
    db.commit()
    return {"ok": True}


@router.post("/operation-costs")
def update_cost(payload: CostUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    row = db.get(OperationCost, payload.operation)
    if row is None:
        row = OperationCost(operation=payload.operation, credits=payload.credits)
        db.add(row)
    else:
        row.credits = payload.credits
    db.commit()
    return {"ok": True, "operation": payload.operation, "credits": payload.credits}


@router.get("/plans")
def plans(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    return [
        {
            "slug": plan.slug,
            "name": plan.name,
            "monthly_credits": plan.monthly_credits,
            "max_file_bytes": plan.max_file_bytes,
            "max_pages": plan.max_pages,
        }
        for plan in db.scalars(select(Plan))
    ]


def _topups(request: Request, db: Session) -> TopupService:
    return TopupService(db, request.app.state.ctx.settings)


@router.get("/payment-settings")
def payment_settings(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    service = _topups(request, db)
    payload = service.get_payment_settings()
    payload["paypal_api_configured"] = service.paypal.enabled
    return payload


@router.patch("/payment-settings")
def update_payment_settings(
    payload: PaymentSettingsUpdate,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    saved = service.save_payment_settings(payload.model_dump(), admin=admin)
    saved["paypal_api_configured"] = service.paypal.enabled
    return saved


@router.get("/topups")
def admin_topups(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    status: str | None = None,
) -> list[dict]:
    service = _topups(request, db)
    return [service.serialize(row, include_user=True) for row in service.list_admin(status=status)]


@router.post("/topups/{topup_id}/confirm")
def confirm_topup(
    topup_id: str,
    payload: TopupReviewRequest,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.confirm(admin, topup_id, note=payload.note), include_user=True)


@router.post("/topups/{topup_id}/reject")
def reject_topup(
    topup_id: str,
    payload: TopupReviewRequest,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.reject(admin, topup_id, note=payload.note), include_user=True)
