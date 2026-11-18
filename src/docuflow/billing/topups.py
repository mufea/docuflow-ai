from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from docuflow.billing.ledger import CreditService
from docuflow.config import Settings
from docuflow.exceptions import ConflictError, NotFoundError, ValidationError
from docuflow.models import AuditLog, CreditTopup, SiteSetting, User
from docuflow.payments.paypal import PayPalClient

PAYMENT_SETTINGS_KEY = "payment_settings"
METHOD_PAYPAL = "paypal"
METHOD_BANK = "bank_transfer"
CURRENCY_USD = "USD"
CURRENCY_IDR = "IDR"
STATUS_PENDING = "pending"
STATUS_SUBMITTED = "submitted"
STATUS_PAID = "paid"
STATUS_REJECTED = "rejected"
STATUS_CANCELLED = "cancelled"
OPEN_STATUSES = {STATUS_PENDING, STATUS_SUBMITTED}
PACKAGE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")

DEFAULT_PACKAGES: list[dict[str, Any]] = [
    {"id": "starter", "name": "Starter", "credits": 50, "usd_cents": 499, "idr": 79_000},
    {"id": "plus", "name": "Plus", "credits": 200, "usd_cents": 1499, "idr": 239_000},
    {"id": "studio", "name": "Studio", "credits": 500, "usd_cents": 3499, "idr": 549_000},
]

EMPTY_SETTINGS: dict[str, Any] = {
    "bank_name": "",
    "account_name": "",
    "account_number": "",
    "branch": "",
    "instructions": "",
    "paypal_email": "",
    "paypal_me_link": "",
    "packages": DEFAULT_PACKAGES,
}


def _now() -> datetime:
    return datetime.now(UTC)


def _text(value: object, *, limit: int) -> str:
    return str(value or "").strip()[:limit]


def new_reference() -> str:
    return "DF" + uuid.uuid4().hex[:8].upper()


def normalize_packages(raw: object) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("Add at least one credit package.")
    seen: set[str] = set()
    packages: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValidationError("Each credit package must be an object.")
        package_id = _text(item.get("id"), limit=40).lower()
        if not PACKAGE_ID_RE.match(package_id):
            raise ValidationError("Package ids must be 2–40 characters of lowercase letters, numbers, or dashes.")
        if package_id in seen:
            raise ValidationError(f"Duplicate package id: {package_id}.")
        seen.add(package_id)
        name = _text(item.get("name"), limit=80)
        if len(name) < 2:
            raise ValidationError("Each package needs a name.")
        try:
            credits = int(item.get("credits") or 0)
            usd_cents = int(item.get("usd_cents") or 0)
            idr = int(item.get("idr") or 0)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Package credits and prices must be whole numbers.") from exc
        if credits < 1 or credits > 100_000:
            raise ValidationError("Package credits must be between 1 and 100000.")
        if usd_cents < 1 or usd_cents > 10_000_000:
            raise ValidationError("USD price must be at least 1 cent.")
        if idr < 1 or idr > 1_000_000_000:
            raise ValidationError("IDR price must be at least 1 rupiah.")
        packages.append(
            {
                "id": package_id,
                "name": name,
                "credits": credits,
                "usd_cents": usd_cents,
                "idr": idr,
            }
        )
    return packages


def normalize_payment_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    source = raw or {}
    packages = source.get("packages")
    return {
        "bank_name": _text(source.get("bank_name"), limit=120),
        "account_name": _text(source.get("account_name"), limit=120),
        "account_number": _text(source.get("account_number"), limit=64),
        "branch": _text(source.get("branch"), limit=120),
        "instructions": _text(source.get("instructions"), limit=2000),
        "paypal_email": _text(source.get("paypal_email"), limit=320).lower(),
        "paypal_me_link": _text(source.get("paypal_me_link"), limit=300),
        "packages": normalize_packages(packages if packages is not None else DEFAULT_PACKAGES),
    }


def bank_configured(settings: dict[str, Any]) -> bool:
    return bool(settings.get("bank_name") and settings.get("account_name") and settings.get("account_number"))


def paypal_manual_configured(settings: dict[str, Any]) -> bool:
    return bool(settings.get("paypal_email") or settings.get("paypal_me_link"))


class TopupService:
    def __init__(self, session: Session, settings: Settings, *, paypal: PayPalClient | None = None) -> None:
        self.session = session
        self.settings = settings
        self.paypal = paypal or PayPalClient(settings)
        self.credits = CreditService(session)

    def get_payment_settings(self) -> dict[str, Any]:
        row = self.session.get(SiteSetting, PAYMENT_SETTINGS_KEY)
        if row is None:
            return dict(EMPTY_SETTINGS)
        try:
            return normalize_payment_settings(row.value if isinstance(row.value, dict) else {})
        except ValidationError:
            merged = dict(EMPTY_SETTINGS)
            if isinstance(row.value, dict):
                for key in EMPTY_SETTINGS:
                    if key != "packages" and key in row.value:
                        merged[key] = row.value[key]
            return normalize_payment_settings(merged)

    def save_payment_settings(self, payload: dict[str, Any], *, admin: User) -> dict[str, Any]:
        normalized = normalize_payment_settings(payload)
        row = self.session.get(SiteSetting, PAYMENT_SETTINGS_KEY)
        if row is None:
            row = SiteSetting(key=PAYMENT_SETTINGS_KEY, value=normalized, updated_by=admin.id)
            self.session.add(row)
        else:
            row.value = normalized
            row.updated_by = admin.id
            row.updated_at = _now()
        self.session.add(
            AuditLog(
                user_id=admin.id,
                action="payment_settings.update",
                resource_type="site_setting",
                resource_id=PAYMENT_SETTINGS_KEY,
                metadata_json={"packages": len(normalized["packages"])},
            )
        )
        self.session.commit()
        return normalized

    def catalog(self) -> dict[str, Any]:
        payment = self.get_payment_settings()
        paypal_mode = "unavailable"
        if self.paypal.enabled:
            paypal_mode = "checkout"
        elif paypal_manual_configured(payment):
            paypal_mode = "manual"
        return {
            "packages": payment["packages"],
            "paypal": {
                "available": paypal_mode != "unavailable",
                "currency": CURRENCY_USD,
                "mode": paypal_mode,
                "email": payment["paypal_email"] if paypal_mode == "manual" else "",
                "me_link": payment["paypal_me_link"] if paypal_mode == "manual" else "",
            },
            "bank_transfer": {
                "available": bank_configured(payment),
                "currency": CURRENCY_IDR,
                "bank_name": payment["bank_name"] if bank_configured(payment) else "",
                "account_name": payment["account_name"] if bank_configured(payment) else "",
                "account_number": payment["account_number"] if bank_configured(payment) else "",
                "branch": payment["branch"] if bank_configured(payment) else "",
                "instructions": payment["instructions"] if bank_configured(payment) else "",
            },
        }

    def create(self, user: User, *, package_id: str, method: str, return_url: str, cancel_url: str) -> CreditTopup:
        payment = self.get_payment_settings()
        package = next((item for item in payment["packages"] if item["id"] == package_id), None)
        if package is None:
            raise ValidationError("Unknown credit package.")
        if method == METHOD_PAYPAL:
            return self._create_paypal(
                user, package=package, payment=payment, return_url=return_url, cancel_url=cancel_url
            )
        if method == METHOD_BANK:
            return self._create_bank(user, package=package, payment=payment)
        raise ValidationError("Choose PayPal or bank transfer.")

    def list_mine(self, user: User) -> list[CreditTopup]:
        return list(
            self.session.scalars(
                select(CreditTopup)
                .where(CreditTopup.user_id == user.id)
                .order_by(CreditTopup.created_at.desc())
                .limit(50)
            )
        )

    def list_admin(self, *, status: str | None = None) -> list[CreditTopup]:
        query = (
            select(CreditTopup)
            .options(selectinload(CreditTopup.owner))
            .order_by(CreditTopup.created_at.desc())
            .limit(200)
        )
        if status:
            query = query.where(CreditTopup.status == status)
        return list(self.session.scalars(query))

    def get_owned(self, user: User, topup_id: str) -> CreditTopup:
        topup = self.session.get(CreditTopup, topup_id)
        if topup is None or topup.user_id != user.id:
            raise NotFoundError("Top-up not found.")
        return topup

    def submit(self, user: User, topup_id: str, *, payer_note: str = "") -> CreditTopup:
        topup = self.get_owned(user, topup_id)
        if topup.status == STATUS_SUBMITTED:
            if payer_note:
                topup.payer_note = _text(payer_note, limit=500)
                topup.updated_at = _now()
                self.session.commit()
            return topup
        if topup.status != STATUS_PENDING:
            raise ConflictError("This top-up can no longer be marked as paid.")
        topup.status = STATUS_SUBMITTED
        topup.payer_note = _text(payer_note, limit=500) or topup.payer_note
        topup.updated_at = _now()
        self.session.commit()
        return topup

    def cancel(self, user: User, topup_id: str) -> CreditTopup:
        topup = self.get_owned(user, topup_id)
        if topup.status not in OPEN_STATUSES:
            raise ConflictError("This top-up can no longer be cancelled.")
        topup.status = STATUS_CANCELLED
        topup.updated_at = _now()
        self.session.commit()
        return topup

    def capture_paypal(self, user: User, topup_id: str, *, paypal_order_id: str | None = None) -> CreditTopup:
        topup = self.get_owned(user, topup_id)
        if topup.method != METHOD_PAYPAL:
            raise ValidationError("This top-up is not a PayPal payment.")
        if topup.status == STATUS_PAID:
            return topup
        if topup.status not in OPEN_STATUSES:
            raise ConflictError("This PayPal top-up can no longer be captured.")
        if not self.paypal.enabled:
            raise ValidationError("PayPal checkout is not configured. An administrator must confirm manual payments.")
        order_id = (paypal_order_id or topup.paypal_order_id or "").strip()
        if not order_id:
            raise ValidationError("Missing PayPal order id.")
        capture = self.paypal.capture_order(order_id)
        if capture.status not in {"COMPLETED", "CAPTURED"}:
            raise ValidationError("PayPal payment is not complete yet.")
        if capture.currency.upper() != CURRENCY_USD:
            raise ValidationError("PayPal paid in an unexpected currency.")
        if capture.amount_cents != topup.amount_minor:
            raise ValidationError("PayPal amount does not match this top-up.")
        if capture.custom_id and capture.custom_id != topup.id:
            raise ValidationError("PayPal order does not match this top-up.")
        if capture.reference_id and capture.reference_id != topup.reference:
            raise ValidationError("PayPal reference does not match this top-up.")
        topup.paypal_order_id = order_id
        topup.paypal_capture_id = capture.capture_id or capture.id
        self._mark_paid(topup, actor=user, note="paypal_capture")
        self.session.commit()
        return topup

    def confirm(self, admin: User, topup_id: str, *, note: str = "") -> CreditTopup:
        topup = self.session.get(CreditTopup, topup_id)
        if topup is None:
            raise NotFoundError("Top-up not found.")
        if topup.status == STATUS_PAID:
            return topup
        if topup.status not in OPEN_STATUSES:
            raise ConflictError("This top-up can no longer be confirmed.")
        self._mark_paid(topup, actor=admin, note=note or "admin_confirm")
        self.session.commit()
        return topup

    def reject(self, admin: User, topup_id: str, *, note: str = "") -> CreditTopup:
        topup = self.session.get(CreditTopup, topup_id)
        if topup is None:
            raise NotFoundError("Top-up not found.")
        if topup.status == STATUS_PAID:
            raise ConflictError("A paid top-up cannot be rejected.")
        if topup.status not in OPEN_STATUSES:
            raise ConflictError("This top-up can no longer be rejected.")
        topup.status = STATUS_REJECTED
        topup.reviewed_by = admin.id
        topup.reviewed_at = _now()
        topup.review_note = _text(note, limit=500)
        topup.updated_at = _now()
        self.session.add(
            AuditLog(
                user_id=admin.id,
                action="credit_topup.reject",
                resource_type="credit_topup",
                resource_id=topup.id,
                metadata_json={"reference": topup.reference},
            )
        )
        self.session.commit()
        return topup

    def serialize(self, topup: CreditTopup, *, include_user: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": topup.id,
            "package_id": topup.package_id,
            "package_name": topup.package_name,
            "credits": topup.credits,
            "method": topup.method,
            "currency": topup.currency,
            "amount_minor": topup.amount_minor,
            "reference": topup.reference,
            "status": topup.status,
            "payer_note": topup.payer_note,
            "paypal_order_id": topup.paypal_order_id,
            "payment": topup.payment_snapshot or {},
            "review_note": topup.review_note,
            "created_at": topup.created_at,
            "updated_at": topup.updated_at,
            "paid_at": topup.paid_at,
        }
        if include_user:
            owner = topup.owner
            if owner is None:
                owner = self.session.get(User, topup.user_id)
            payload["user_id"] = topup.user_id
            payload["user_email"] = owner.email if owner else ""
            payload["user_name"] = owner.name if owner else ""
        return payload

    def _create_paypal(
        self,
        user: User,
        *,
        package: dict[str, Any],
        payment: dict[str, Any],
        return_url: str,
        cancel_url: str,
    ) -> CreditTopup:
        checkout = self.paypal.enabled
        manual = paypal_manual_configured(payment)
        if not checkout and not manual:
            raise ValidationError(
                "PayPal is not configured yet. Ask an administrator to add a PayPal email or API keys."
            )
        snapshot: dict[str, Any] = {
            "mode": "checkout" if checkout else "manual",
            "currency": CURRENCY_USD,
            "email": payment["paypal_email"] if not checkout else "",
            "me_link": payment["paypal_me_link"] if not checkout else "",
        }
        topup = self._new_topup(
            user,
            package=package,
            method=METHOD_PAYPAL,
            currency=CURRENCY_USD,
            amount_minor=int(package["usd_cents"]),
            snapshot=snapshot,
        )
        self.session.add(topup)
        self.session.flush()
        if checkout:
            order = self.paypal.create_order(
                amount_cents=topup.amount_minor,
                reference=topup.reference,
                custom_id=topup.id,
                return_url=f"{return_url}?topup={topup.id}&capture=1",
                cancel_url=f"{cancel_url}?topup={topup.id}&cancelled=1",
            )
            topup.paypal_order_id = order.id
            snapshot["approval_url"] = order.approval_url
            snapshot["paypal_order_id"] = order.id
            topup.payment_snapshot = snapshot
        self.session.commit()
        return topup

    def _create_bank(self, user: User, *, package: dict[str, Any], payment: dict[str, Any]) -> CreditTopup:
        if not bank_configured(payment):
            raise ValidationError("Bank transfer is not configured yet. Ask an administrator to add account details.")
        snapshot = {
            "mode": "instructions",
            "currency": CURRENCY_IDR,
            "bank_name": payment["bank_name"],
            "account_name": payment["account_name"],
            "account_number": payment["account_number"],
            "branch": payment["branch"],
            "instructions": payment["instructions"],
        }
        topup = self._new_topup(
            user,
            package=package,
            method=METHOD_BANK,
            currency=CURRENCY_IDR,
            amount_minor=int(package["idr"]),
            snapshot=snapshot,
        )
        self.session.add(topup)
        self.session.commit()
        return topup

    def _new_topup(
        self,
        user: User,
        *,
        package: dict[str, Any],
        method: str,
        currency: str,
        amount_minor: int,
        snapshot: dict[str, Any],
    ) -> CreditTopup:
        return CreditTopup(
            user_id=user.id,
            package_id=package["id"],
            package_name=package["name"],
            credits=int(package["credits"]),
            method=method,
            currency=currency,
            amount_minor=amount_minor,
            reference=new_reference(),
            status=STATUS_PENDING,
            payment_snapshot=snapshot,
        )

    def _mark_paid(self, topup: CreditTopup, *, actor: User, note: str) -> None:
        user = self.session.get(User, topup.user_id)
        if user is None:
            raise NotFoundError("User not found.")
        self.credits.grant(
            user,
            topup.credits,
            reason=f"Credit top-up {topup.reference} ({topup.method})",
            idempotency_key=f"topup:{topup.id}",
            payment_id=topup.id,
        )
        topup.status = STATUS_PAID
        topup.paid_at = _now()
        topup.reviewed_by = actor.id
        topup.reviewed_at = _now()
        topup.review_note = _text(note, limit=500)
        topup.updated_at = _now()
        self.session.add(
            AuditLog(
                user_id=actor.id,
                action="credit_topup.paid",
                resource_type="credit_topup",
                resource_id=topup.id,
                metadata_json={"reference": topup.reference, "credits": topup.credits, "method": topup.method},
            )
        )
