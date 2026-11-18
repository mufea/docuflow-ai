from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docuflow.api.deps import get_db, require_csrf, require_user
from docuflow.api.schemas import (
    LedgerOut,
    LedgerPage,
    PlanOut,
    TopupCaptureRequest,
    TopupCreateRequest,
    TopupNoteRequest,
)
from docuflow.billing.ledger import CreditService
from docuflow.billing.topups import TopupService
from docuflow.models import CreditLedger, OperationCost, Plan, User

router = APIRouter(prefix="/v1/billing", tags=["billing"])


def _topups(request: Request, db: Session) -> TopupService:
    return TopupService(db, request.app.state.ctx.settings)


@router.get("/plans", response_model=list[PlanOut])
def list_plans(db: Session = Depends(get_db)) -> list[PlanOut]:
    plans = db.scalars(select(Plan).where(Plan.is_public.is_(True)))
    return [
        PlanOut(
            slug=plan.slug,
            name=plan.name,
            monthly_credits=plan.monthly_credits,
            max_file_bytes=plan.max_file_bytes,
            max_pages=plan.max_pages,
            max_ai_requests_per_day=plan.max_ai_requests_per_day,
            features=plan.features or {},
        )
        for plan in plans
    ]


@router.get("/usage")
def usage(user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict:
    account = CreditService(db).ensure_account(user)
    costs = {row.operation: row.credits for row in db.scalars(select(OperationCost))}
    return {
        "plan": user.plan_slug,
        "balance": account.balance,
        "reserved": account.reserved,
        "available": account.balance - account.reserved,
        "period_allowance": account.period_allowance,
        "period_used": account.period_used,
        "operation_costs": costs,
        "policy": {
            "refund_failed_jobs": True,
            "allow_negative_credits": False,
            "integer_credits_only": True,
        },
    }


@router.get("/ledger", response_model=LedgerPage)
def ledger(
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> LedgerPage:
    owned = CreditLedger.user_id == user.id
    total = db.scalar(select(func.count()).select_from(CreditLedger).where(owned)) or 0
    rows = db.scalars(
        select(CreditLedger)
        .where(owned)
        .order_by(CreditLedger.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return LedgerPage(
        items=[
            LedgerOut(
                id=row.id,
                amount=row.amount,
                entry_type=row.entry_type,
                description=row.description,
                job_id=row.job_id,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/checkout")
def checkout(request: Request, user: User = Depends(require_user)) -> dict:
    plan = request.query_params.get("plan") or "free"
    return {
        "status": "not_activated",
        "message": "All accounts use the Free plan. Paid checkout is disabled. Buy extra credits from Billing instead.",
        "plan": plan,
        "providers": ["paypal", "bank_transfer"],
        "next_step": "Open /app/billing to top up credits with PayPal (USD) or bank transfer (IDR).",
    }


@router.get("/topups/catalog")
def topup_catalog(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict:
    return _topups(request, db).catalog()


@router.get("/topups")
def list_topups(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)) -> list[dict]:
    service = _topups(request, db)
    return [service.serialize(row) for row in service.list_mine(user)]


@router.get("/topups/{topup_id}")
def get_topup(
    topup_id: str, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.get_owned(user, topup_id))


@router.post("/topups")
def create_topup(
    payload: TopupCreateRequest,
    request: Request,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    billing_url = f"{request.app.state.ctx.settings.public_web_url.rstrip('/')}/app/billing"
    topup = service.create(
        user,
        package_id=payload.package_id,
        method=payload.method,
        return_url=billing_url,
        cancel_url=billing_url,
    )
    return service.serialize(topup)


@router.post("/topups/{topup_id}/submit")
def submit_topup(
    topup_id: str,
    payload: TopupNoteRequest,
    request: Request,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.submit(user, topup_id, payer_note=payload.payer_note))


@router.post("/topups/{topup_id}/capture")
def capture_topup(
    topup_id: str,
    payload: TopupCaptureRequest,
    request: Request,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.capture_paypal(user, topup_id, paypal_order_id=payload.paypal_order_id))


@router.post("/topups/{topup_id}/cancel")
def cancel_topup(
    topup_id: str,
    request: Request,
    user: User = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    service = _topups(request, db)
    return service.serialize(service.cancel(user, topup_id))
