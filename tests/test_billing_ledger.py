from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import CreditLedger, User
from tests.conftest import register_and_login


def test_ledger_is_scoped_to_the_signed_in_user(client: TestClient) -> None:
    register_and_login(client, "owner@example.com")
    register_and_login(client, "other@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        owner = session.scalar(select(User).where(User.email == "owner@example.com"))
        stranger = session.scalar(select(User).where(User.email == "other@example.com"))
        assert owner is not None and stranger is not None
        session.add(
            CreditLedger(
                user_id=owner.id,
                amount=5,
                entry_type="grant",
                description="owner grant",
                idempotency_key="ledger-owner-1",
            )
        )
        session.add(
            CreditLedger(
                user_id=stranger.id,
                amount=9,
                entry_type="grant",
                description="other grant",
                idempotency_key="ledger-other-1",
            )
        )
        session.commit()
    finally:
        session.close()

    client.post("/v1/auth/logout")
    client.post("/v1/auth/login", json={"email": "owner@example.com", "password": "super-secret-1"})
    payload = client.get("/v1/billing/ledger").json()
    assert payload["page"] == 1
    assert payload["page_size"] == 20
    descriptions = [row["description"] for row in payload["items"]]
    assert "owner grant" in descriptions
    assert "other grant" not in descriptions
    assert payload["total"] == len(payload["items"])


def test_ledger_pagination(client: TestClient) -> None:
    register_and_login(client, "buyer@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        buyer = session.scalar(select(User).where(User.email == "buyer@example.com"))
        assert buyer is not None
        start = datetime(2099, 1, 1, 8, 0, tzinfo=UTC)
        for index in range(5):
            session.add(
                CreditLedger(
                    user_id=buyer.id,
                    amount=-(index + 1),
                    entry_type="settle",
                    description=f"entry-{index}",
                    created_at=start + timedelta(minutes=index),
                    idempotency_key=f"ledger-page-{index}",
                )
            )
        session.commit()
    finally:
        session.close()

    first = client.get("/v1/billing/ledger", params={"page": 1, "page_size": 2})
    assert first.status_code == 200, first.text
    first_payload = first.json()
    assert first_payload["page"] == 1
    assert first_payload["page_size"] == 2
    assert first_payload["total"] >= 5
    assert [row["description"] for row in first_payload["items"]] == ["entry-4", "entry-3"]

    third = client.get("/v1/billing/ledger", params={"page": 3, "page_size": 2})
    assert third.status_code == 200, third.text
    assert third.json()["items"][0]["description"] == "entry-0"
