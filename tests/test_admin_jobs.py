from __future__ import annotations

from datetime import UTC, datetime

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
    rows = response.json()
    compress = next(row for row in rows if row["operation"] == "compress")
    assert compress["user_email"] == "buyer@example.com"
    assert compress["status"] == "completed"
    assert compress["error_code"] is None
    assert compress["created_at"].startswith("2026-11-18T08:16:00")
