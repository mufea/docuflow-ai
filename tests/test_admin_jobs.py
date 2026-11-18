from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import Job, User
from tests.conftest import register_and_login


def _promote(client: TestClient, email: str) -> None:
    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = "admin"
        session.commit()
    finally:
        session.close()


def test_regular_user_cannot_list_admin_jobs(client: TestClient) -> None:
    register_and_login(client)
    response = client.get("/v1/admin/jobs")
    assert response.status_code == 403


def test_admin_jobs_include_user_email_and_timestamp(client: TestClient) -> None:
    register_and_login(client, "buyer@example.com")
    created_at = datetime(2026, 11, 18, 8, 16, tzinfo=UTC)
    session = client.app.state.ctx.session_factory()
    try:
        buyer = session.scalar(select(User).where(User.email == "buyer@example.com"))
        assert buyer is not None
        session.add(
            Job(
                user_id=buyer.id,
                operation="compress",
                status="completed",
                created_at=created_at,
            )
        )
        session.commit()
    finally:
        session.close()

    client.post("/v1/auth/logout")
    register_and_login(client, "admin@example.com")
    _promote(client, "admin@example.com")
    response = client.get("/v1/admin/jobs")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["page"] == 1
    assert payload["page_size"] == 20
    assert payload["total"] >= 1
    compress = next(row for row in payload["items"] if row["operation"] == "compress")
    assert compress["user_email"] == "buyer@example.com"
    assert compress["status"] == "completed"
    assert compress["error_code"] is None
    assert compress["created_at"].startswith("2026-11-18T08:16:00")


def test_admin_jobs_pagination(client: TestClient) -> None:
    register_and_login(client, "buyer@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        buyer = session.scalar(select(User).where(User.email == "buyer@example.com"))
        assert buyer is not None
        start = datetime(2026, 11, 18, 8, 0, tzinfo=UTC)
        for index in range(5):
            session.add(
                Job(
                    user_id=buyer.id,
                    operation=f"job-{index}",
                    status="completed",
                    created_at=start + timedelta(minutes=index),
                )
            )
        session.commit()
    finally:
        session.close()

    client.post("/v1/auth/logout")
    register_and_login(client, "admin@example.com")
    _promote(client, "admin@example.com")

    first = client.get("/v1/admin/jobs", params={"page": 1, "page_size": 2})
    assert first.status_code == 200, first.text
    first_payload = first.json()
    assert first_payload["page"] == 1
    assert first_payload["page_size"] == 2
    assert first_payload["total"] == 5
    assert [row["operation"] for row in first_payload["items"]] == ["job-4", "job-3"]

    second = client.get("/v1/admin/jobs", params={"page": 3, "page_size": 2})
    assert second.status_code == 200, second.text
    second_payload = second.json()
    assert second_payload["page"] == 3
    assert [row["operation"] for row in second_payload["items"]] == ["job-0"]
