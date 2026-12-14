from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from docuflow.api.deps import get_db, require_admin, require_admin_csrf
from docuflow.api.schemas import AdminUserUpdate, PaymentSettingsUpdate, TopupReviewRequest
from docuflow.billing.domain import admin_grant_idempotency_key
from docuflow.billing.ledger import CreditService
from docuflow.billing.topups import TopupService
from docuflow.models import Job, OperationCost, Plan, User
from docuflow.services.admin_users import AdminUserService, UserStatusFilter
from docuflow.services.auth import AuthService
from docuflow.services.documents import DocumentService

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


def _client_ip(request: Request) -> str | None:
    client = request.client
    if client is None or not client.host:
        return None
    return client.host[:64]


def _admin_users(request: Request, db: Session) -> AdminUserService:
    ctx = request.app.state.ctx
    return AdminUserService(
        db,
        documents=DocumentService(db, ctx.storage, ctx.settings),
        auth=AuthService(db, ctx.settings, ctx.email),
    )


@router.get("/users")
def users(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=320),
    status: UserStatusFilter | None = Query(default=None),
    plan: str | None = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    return AdminUserService(db).list_users(q=q, status=status, plan=plan, page=page, page_size=page_size)


@router.get("/users/{user_id}")
def user_detail(user_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    return AdminUserService(db).get_user(user_id)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    payload: AdminUserUpdate,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _admin_users(request, db).update_user(
        admin,
        user_id,
        name=payload.name,
        email=str(payload.email) if payload.email is not None else None,
        ip_address=_client_ip(request),
    )


@router.post("/users/{user_id}/block")
def block_user(
    user_id: str,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _admin_users(request, db).block_user(admin, user_id, ip_address=_client_ip(request))


@router.post("/users/{user_id}/unblock")
def unblock_user(
    user_id: str,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _admin_users(request, db).unblock_user(admin, user_id, ip_address=_client_ip(request))


@router.delete("/users/{user_id}")
def delete_user(
    user_id: str,
    request: Request,
    admin: User = Depends(require_admin_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _admin_users(request, db).delete_user(admin, user_id, ip_address=_client_ip(request))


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
def grant_credits(
    payload: CreditAdjust, admin: User = Depends(require_admin_csrf), db: Session = Depends(get_db)
) -> dict:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        from docuflow.exceptions import NotFoundError

        raise NotFoundError("User not found.")
    CreditService(db).grant(
        user,
        payload.amount,
        reason=f"admin:{admin.id}:{payload.reason}",
        idempotency_key=admin_grant_idempotency_key(
            admin_id=admin.id,
            user_id=user.id,
            reason=payload.reason,
            amount=payload.amount,
        ),
    )
    db.commit()
    return {"ok": True}


@router.post("/operation-costs")
def update_cost(payload: CostUpdate, admin: User = Depends(require_admin_csrf), db: Session = Depends(get_db)) -> dict:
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
