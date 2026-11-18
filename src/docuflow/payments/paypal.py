from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from docuflow.config import Settings
from docuflow.exceptions import TransientError, ValidationError

SANDBOX_API = "https://api-m.sandbox.paypal.com"
LIVE_API = "https://api-m.paypal.com"


def usd_cents_to_paypal(cents: int) -> str:
    if cents <= 0:
        raise ValidationError("PayPal amount must be positive.")
    return f"{cents // 100}.{cents % 100:02d}"


def paypal_value_to_cents(value: str) -> int:
    try:
        dollars, _, cents = value.partition(".")
        cents = (cents + "00")[:2]
        return int(dollars) * 100 + int(cents or "0")
    except ValueError as exc:
        raise ValidationError("PayPal returned an invalid amount.") from exc


@dataclass(frozen=True, slots=True)
class PayPalOrder:
    id: str
    approval_url: str


@dataclass(frozen=True, slots=True)
class PayPalCapture:
    id: str
    order_id: str
    status: str
    amount_cents: int
    currency: str
    custom_id: str
    reference_id: str
    capture_id: str


class PayPalClient:
    def __init__(self, settings: Settings, *, http: httpx.Client | None = None) -> None:
        self.settings = settings
        self._http = http
        self._token: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def client_id(self) -> str:
        return (self.settings.paypal_client_id or "").strip()

    @property
    def client_secret(self) -> str:
        return (self.settings.reveal_secret(self.settings.paypal_client_secret) or "").strip()

    @property
    def base_url(self) -> str:
        return LIVE_API if self.settings.paypal_mode == "live" else SANDBOX_API

    def create_order(
        self,
        *,
        amount_cents: int,
        reference: str,
        custom_id: str,
        return_url: str,
        cancel_url: str,
    ) -> PayPalOrder:
        self._require_enabled()
        body = {
            "intent": "CAPTURE",
            "purchase_units": [
                {
                    "reference_id": reference,
                    "custom_id": custom_id,
                    "amount": {"currency_code": "USD", "value": usd_cents_to_paypal(amount_cents)},
                    "description": f"DocuFlow AI credit top-up {reference}",
                }
            ],
            "application_context": {
                "brand_name": "DocuFlow AI",
                "user_action": "PAY_NOW",
                "return_url": return_url,
                "cancel_url": cancel_url,
            },
        }
        data = self._request("POST", "/v2/checkout/orders", json=body)
        order_id = str(data.get("id") or "")
        approval = ""
        for link in data.get("links") or []:
            if isinstance(link, dict) and link.get("rel") == "approve":
                approval = str(link.get("href") or "")
                break
        if not order_id or not approval:
            raise TransientError("PayPal did not return a checkout URL.")
        return PayPalOrder(id=order_id, approval_url=approval)

    def capture_order(self, order_id: str) -> PayPalCapture:
        self._require_enabled()
        if not order_id.strip():
            raise ValidationError("Missing PayPal order id.")
        data = self._request("POST", f"/v2/checkout/orders/{order_id}/capture", json={})
        units = data.get("purchase_units") or []
        unit = units[0] if units and isinstance(units[0], dict) else {}
        captures = ((unit.get("payments") or {}).get("captures") or []) if isinstance(unit, dict) else []
        capture = captures[0] if captures and isinstance(captures[0], dict) else {}
        raw_amount = capture.get("amount")
        amount = raw_amount if isinstance(raw_amount, dict) else {}
        return PayPalCapture(
            id=str(data.get("id") or order_id),
            order_id=str(data.get("id") or order_id),
            status=str(data.get("status") or capture.get("status") or ""),
            amount_cents=paypal_value_to_cents(str(amount.get("value") or "0")),
            currency=str(amount.get("currency_code") or ""),
            custom_id=str(unit.get("custom_id") or ""),
            reference_id=str(unit.get("reference_id") or ""),
            capture_id=str(capture.get("id") or ""),
        )

    def _require_enabled(self) -> None:
        if not self.enabled:
            raise ValidationError("PayPal checkout is not configured.")

    def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        headers = {
            "Authorization": f"Bearer {self._access_token()}",
            "Content-Type": "application/json",
        }
        try:
            response = self._client().request(method, f"{self.base_url}{path}", headers=headers, timeout=20, **kwargs)
        except httpx.HTTPError as exc:
            raise TransientError("PayPal is temporarily unreachable.") from exc
        if response.status_code >= 500:
            raise TransientError("PayPal is temporarily unavailable.")
        if response.status_code >= 400:
            raise ValidationError("PayPal rejected this payment.", details={"status": response.status_code})
        data = response.json()
        if not isinstance(data, dict):
            raise TransientError("PayPal returned an unexpected response.")
        return data

    def _access_token(self) -> str:
        if self._token:
            return self._token
        try:
            response = self._client().post(
                f"{self.base_url}/v1/oauth2/token",
                data={"grant_type": "client_credentials"},
                auth=(self.client_id, self.client_secret),
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise TransientError("PayPal is temporarily unreachable.") from exc
        if response.status_code >= 400:
            raise ValidationError("PayPal credentials were rejected.")
        token = str(response.json().get("access_token") or "")
        if not token:
            raise TransientError("PayPal did not return an access token.")
        self._token = token
        return token

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client()
        return self._http
