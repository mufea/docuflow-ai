from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import Job, User
from tests.conftest import register_and_login


def test_billing_and_admin_routes_require_a_signed_in_user(client: TestClient) -> None:
    assert client.get("/v1/billing/usage").status_code == 401
    assert client.get("/v1/billing/ledger").status_code == 401
    assert client.get("/v1/jobs/missing-job").status_code == 401
    denied = client.post(
        "/v1/admin/credits",
        json={"email": "owner@example.com", "amount": 5, "reason": "should fail"},
    )
    assert denied.status_code == 401


def test_ledger_and_job_routes_stay_inside_the_signed_in_account(client: TestClient) -> None:
    register_and_login(client, "owner@example.com")
    usage = client.get("/v1/billing/usage")
    assert usage.status_code == 200
    owner_ledger = client.get("/v1/billing/ledger")
    assert owner_ledger.status_code == 200
    owner_ids = {item["id"] for item in owner_ledger.json()["items"]}
    assert owner_ids
    session = client.app.state.ctx.session_factory()
    try:
        owner = session.scalar(select(User).where(User.email == "owner@example.com"))
        assert owner is not None
        job = Job(user_id=owner.id, operation="merge", status="queued", credits_reserved=1)
        session.add(job)
        session.commit()
        job_id = job.id
    finally:
        session.close()

    register_and_login(client, "other@example.com")
    other_ledger = client.get("/v1/billing/ledger")
    assert other_ledger.status_code == 200
    other_items = other_ledger.json()["items"]
    assert owner_ids.isdisjoint({item["id"] for item in other_items})
    assert all(item["job_id"] != job_id for item in other_items)
    assert client.get(f"/v1/jobs/{job_id}").status_code == 403

    register_and_login(client, "owner@example.com")
    restored = {item["id"] for item in client.get("/v1/billing/ledger").json()["items"]}
    assert restored == owner_ids
    assert client.get(f"/v1/jobs/{job_id}").status_code == 200


def test_admin_credit_grant_requires_admin_and_csrf(client: TestClient) -> None:
    register_and_login(client, "member@example.com")
    payload = {"email": "member@example.com", "amount": 5, "reason": "bonus"}
    headers = {"X-CSRF-Token": client.cookies.get("df_csrf") or "", "Origin": "http://testserver"}
    assert client.post("/v1/admin/credits", json=payload, headers=headers).status_code == 403

    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == "member@example.com"))
        assert user is not None
        user.role = "admin"
        session.commit()
    finally:
        session.close()

    assert client.post("/v1/admin/credits", json=payload).status_code == 403
    granted = client.post("/v1/admin/credits", json=payload, headers=headers)
    assert granted.status_code == 200, granted.text
    usage = client.get("/v1/billing/usage")
    assert usage.status_code == 200
    assert usage.json()["balance"] >= 5
