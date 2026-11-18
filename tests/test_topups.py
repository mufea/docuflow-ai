from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import User
from docuflow.payments.paypal import PayPalCapture, PayPalOrder, paypal_value_to_cents, usd_cents_to_paypal
from tests.conftest import register_and_login


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("df_csrf") or "", "Origin": "http://testserver"}


def promote_admin(client: TestClient, email: str) -> None:
    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = "admin"
        session.commit()
    finally:
        session.close()


def login_admin(client: TestClient, email: str = "admin@example.com") -> dict:
    auth = register_and_login(client, email)
    promote_admin(client, email)
    return auth


def payment_payload(**overrides: object) -> dict:
    body: dict = {
        "bank_name": "BCA",
        "account_name": "PT DocuFlow",
        "account_number": "1234567890",
        "branch": "Jakarta",
        "instructions": "Transfer exactly the IDR amount and include the DF reference.",
        "paypal_email": "paypal@docuflow.test",
        "paypal_me_link": "https://paypal.me/docuflow",
        "packages": [
            {"id": "starter", "name": "Starter", "credits": 50, "usd_cents": 499, "idr": 79000},
            {"id": "plus", "name": "Plus", "credits": 200, "usd_cents": 1499, "idr": 239000},
        ],
    }
    body.update(overrides)
    return body


def test_usd_cents_to_paypal() -> None:
    assert usd_cents_to_paypal(499) == "4.99"
    assert usd_cents_to_paypal(1000) == "10.00"
    assert paypal_value_to_cents("4.99") == 499
    assert paypal_value_to_cents("10.00") == 1000


def test_catalog_hides_unconfigured_methods(client: TestClient) -> None:
    register_and_login(client)
    catalog = client.get("/v1/billing/topups/catalog").json()
    assert catalog["paypal"]["available"] is False
    assert catalog["bank_transfer"]["available"] is False
    assert catalog["paypal"]["currency"] == "USD"
    assert catalog["bank_transfer"]["currency"] == "IDR"
    assert len(catalog["packages"]) >= 1


def test_regular_user_cannot_write_payment_settings(client: TestClient) -> None:
    register_and_login(client)
    response = client.patch("/v1/admin/payment-settings", json=payment_payload(), headers=csrf(client))
    assert response.status_code == 403


def test_bank_transfer_idr_from_admin_settings(client: TestClient) -> None:
    login_admin(client)
    saved = client.patch("/v1/admin/payment-settings", json=payment_payload(), headers=csrf(client))
    assert saved.status_code == 200, saved.text
    assert saved.json()["account_number"] == "1234567890"

    client.post("/v1/auth/logout")
    register_and_login(client, "buyer@example.com")
    catalog = client.get("/v1/billing/topups/catalog").json()
    assert catalog["bank_transfer"]["available"] is True
    assert catalog["bank_transfer"]["account_number"] == "1234567890"
    assert catalog["paypal"]["available"] is True
    assert catalog["paypal"]["mode"] == "manual"
    assert catalog["paypal"]["currency"] == "USD"

    created = client.post(
        "/v1/billing/topups",
        json={"package_id": "starter", "method": "bank_transfer"},
        headers=csrf(client),
    )
    assert created.status_code == 200, created.text
    topup = created.json()
    assert topup["currency"] == "IDR"
    assert topup["amount_minor"] == 79000
    assert topup["credits"] == 50
    assert topup["status"] == "pending"
    assert topup["payment"]["account_number"] == "1234567890"
    assert topup["reference"].startswith("DF")

    before = client.get("/v1/auth/me").json()["credits_available"]
    submitted = client.post(
        f"/v1/billing/topups/{topup['id']}/submit",
        json={"payer_note": "BCA 12:01, nama Ada"},
        headers=csrf(client),
    )
    assert submitted.json()["status"] == "submitted"
    assert client.get("/v1/auth/me").json()["credits_available"] == before

    client.post("/v1/auth/logout")
    login_admin(client)
    confirmed = client.post(
        f"/v1/admin/topups/{topup['id']}/confirm",
        json={"note": "received"},
        headers=csrf(client),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "paid"

    duplicate = client.post(
        f"/v1/admin/topups/{topup['id']}/confirm",
        json={"note": "again"},
        headers=csrf(client),
    )
    assert duplicate.json()["status"] == "paid"

    client.post("/v1/auth/logout")
    client.post("/v1/auth/login", json={"email": "buyer@example.com", "password": "super-secret-1"})
    after = client.get("/v1/auth/me").json()["credits_available"]
    assert after == before + 50
    ledger = client.get("/v1/billing/ledger").json()
    grants = [row for row in ledger["items"] if "Credit top-up" in row["description"]]
    assert len(grants) == 1
    assert grants[0]["amount"] == 50


def test_user_cannot_confirm_own_topup(client: TestClient) -> None:
    login_admin(client)
    client.patch("/v1/admin/payment-settings", json=payment_payload(), headers=csrf(client))
    client.post("/v1/auth/logout")
    register_and_login(client, "self@example.com")
    created = client.post(
        "/v1/billing/topups",
        json={"package_id": "starter", "method": "bank_transfer"},
        headers=csrf(client),
    ).json()
    denied = client.post(
        f"/v1/admin/topups/{created['id']}/confirm",
        json={"note": "nope"},
        headers=csrf(client),
    )
    assert denied.status_code == 403
    assert client.get("/v1/auth/me").json()["plan_slug"] == "free"


def test_rejected_bank_transfer_does_not_grant(client: TestClient) -> None:
    login_admin(client)
    client.patch("/v1/admin/payment-settings", json=payment_payload(), headers=csrf(client))
    client.post("/v1/auth/logout")
    register_and_login(client, "reject@example.com")
    before = client.get("/v1/auth/me").json()["credits_available"]
    created = client.post(
        "/v1/billing/topups",
        json={"package_id": "plus", "method": "bank_transfer"},
        headers=csrf(client),
    ).json()
    client.post("/v1/auth/logout")
    login_admin(client)
    rejected = client.post(
        f"/v1/admin/topups/{created['id']}/reject",
        json={"note": "wrong amount"},
        headers=csrf(client),
    )
    assert rejected.json()["status"] == "rejected"
    client.post("/v1/auth/logout")
    client.post("/v1/auth/login", json={"email": "reject@example.com", "password": "super-secret-1"})
    assert client.get("/v1/auth/me").json()["credits_available"] == before


def test_manual_paypal_is_usd_and_needs_admin(client: TestClient) -> None:
    login_admin(client)
    client.patch(
        "/v1/admin/payment-settings",
        json=payment_payload(bank_name="", account_name="", account_number=""),
        headers=csrf(client),
    )
    client.post("/v1/auth/logout")
    register_and_login(client, "paypal-user@example.com")
    catalog = client.get("/v1/billing/topups/catalog").json()
    assert catalog["bank_transfer"]["available"] is False
    assert catalog["paypal"]["mode"] == "manual"
    created = client.post(
        "/v1/billing/topups",
        json={"package_id": "starter", "method": "paypal"},
        headers=csrf(client),
    )
    assert created.status_code == 200, created.text
    topup = created.json()
    assert topup["currency"] == "USD"
    assert topup["amount_minor"] == 499
    assert topup["payment"]["mode"] == "manual"
    assert topup["payment"]["email"] == "paypal@docuflow.test"
    before = client.get("/v1/auth/me").json()["credits_available"]
    capture = client.post(f"/v1/billing/topups/{topup['id']}/capture", json={}, headers=csrf(client))
    assert capture.status_code == 422
    assert client.get("/v1/auth/me").json()["credits_available"] == before


def test_paypal_checkout_capture_grants_once(client: TestClient, monkeypatch) -> None:
    class FakePayPal:
        last: dict = {}

        def __init__(self, settings, **kwargs):
            self.enabled = True

        def create_order(self, *, amount_cents, reference, custom_id, return_url, cancel_url):
            type(self).last = {
                "custom_id": custom_id,
                "reference": reference,
                "amount_cents": amount_cents,
            }
            assert "capture=1" in return_url
            return PayPalOrder(id="ORDER-1", approval_url="https://paypal.test/approve")

        def capture_order(self, order_id: str) -> PayPalCapture:
            last = type(self).last
            return PayPalCapture(
                id=order_id,
                order_id=order_id,
                status="COMPLETED",
                amount_cents=int(last["amount_cents"]),
                currency="USD",
                custom_id=str(last["custom_id"]),
                reference_id=str(last["reference"]),
                capture_id="CAP-1",
            )

    monkeypatch.setattr("docuflow.billing.topups.PayPalClient", FakePayPal)
    login_admin(client)
    client.patch("/v1/admin/payment-settings", json=payment_payload(), headers=csrf(client))
    client.post("/v1/auth/logout")
    register_and_login(client, "checkout@example.com")
    before = client.get("/v1/auth/me").json()["credits_available"]
    created = client.post(
        "/v1/billing/topups",
        json={"package_id": "starter", "method": "paypal"},
        headers=csrf(client),
    )
    assert created.status_code == 200, created.text
    topup = created.json()
    assert topup["currency"] == "USD"
    assert topup["payment"]["mode"] == "checkout"
    assert topup["payment"]["approval_url"] == "https://paypal.test/approve"
    browsing_back = client.get(f"/v1/billing/topups/{topup['id']}")
    assert browsing_back.json()["status"] == "pending"
    assert client.get("/v1/auth/me").json()["credits_available"] == before
    captured = client.post(
        f"/v1/billing/topups/{topup['id']}/capture",
        json={"paypal_order_id": "ORDER-1"},
        headers=csrf(client),
    )
    assert captured.status_code == 200, captured.text
    assert captured.json()["status"] == "paid"
    again = client.post(
        f"/v1/billing/topups/{topup['id']}/capture",
        json={"paypal_order_id": "ORDER-1"},
        headers=csrf(client),
    )
    assert again.json()["status"] == "paid"
    assert client.get("/v1/auth/me").json()["credits_available"] == before + 50


def test_unconfigured_bank_create_fails(client: TestClient) -> None:
    register_and_login(client)
    response = client.post(
        "/v1/billing/topups",
        json={"package_id": "starter", "method": "bank_transfer"},
        headers=csrf(client),
    )
    assert response.status_code == 422
