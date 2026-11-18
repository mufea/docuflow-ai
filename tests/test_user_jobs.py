from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import Job, User
from tests.conftest import register_and_login


def test_user_jobs_are_scoped_and_paginated(client: TestClient) -> None:
    register_and_login(client, "owner@example.com")
    register_and_login(client, "other@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        owner = session.scalar(select(User).where(User.email == "owner@example.com"))
        stranger = session.scalar(select(User).where(User.email == "other@example.com"))
        assert owner is not None and stranger is not None
        start = datetime(2099, 1, 1, 8, 0, tzinfo=UTC)
        for index in range(5):
            session.add(
                Job(
                    user_id=owner.id,
                    operation=f"job-{index}",
                    status="completed",
                    created_at=start + timedelta(minutes=index),
                    idempotency_key=f"owner-job-{index}",
                )
            )
        session.add(
            Job(
                user_id=stranger.id,
                operation="other-job",
                status="completed",
                created_at=start + timedelta(hours=1),
                idempotency_key="other-job-1",
            )
        )
        session.commit()
    finally:
        session.close()

    client.post("/v1/auth/logout")
    client.post("/v1/auth/login", json={"email": "owner@example.com", "password": "super-secret-1"})

    first = client.get("/v1/jobs", params={"page": 1, "page_size": 2})
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["page"] == 1
    assert payload["page_size"] == 2
    assert payload["total"] == 5
    assert [row["operation"] for row in payload["items"]] == ["job-4", "job-3"]
    assert all(row["operation"] != "other-job" for row in payload["items"])

    third = client.get("/v1/jobs", params={"page": 3, "page_size": 2})
    assert third.status_code == 200, third.text
    assert [row["operation"] for row in third.json()["items"]] == ["job-0"]


def test_user_jobs_default_page_size_is_20(client: TestClient) -> None:
    register_and_login(client)
    payload = client.get("/v1/jobs").json()
    assert payload["page"] == 1
    assert payload["page_size"] == 20
    assert payload["total"] == 0
    assert payload["items"] == []
