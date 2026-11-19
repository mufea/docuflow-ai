from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from docuflow.models import Document, Job, StorageDeletion, User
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


def test_remove_job_deletes_history_result_metadata_and_storage(
    client: TestClient,
    app,
    tmp_path: Path,
) -> None:
    auth = register_and_login(client)
    user_id = auth["user"]["id"]
    input_key = f"{user_id}/input.pdf"
    result_key = f"{user_id}/result.pdf"
    input_source = tmp_path / "input.pdf"
    result_source = tmp_path / "result.pdf"
    input_source.write_bytes(b"input")
    result_source.write_bytes(b"result")
    app.state.ctx.storage.put(input_key, input_source, "application/pdf")
    app.state.ctx.storage.put(result_key, result_source, "application/pdf")

    db = app.state.ctx.session_factory()
    try:
        expires_at = datetime.now(UTC) + timedelta(hours=1)
        input_document = Document(
            id="input-document",
            user_id=user_id,
            original_filename="input.pdf",
            content_type="application/pdf",
            kind="pdf",
            byte_size=5,
            storage_key=input_key,
            sha256="a" * 64,
            origin="upload",
            expires_at=expires_at,
        )
        result_document = Document(
            id="result-document",
            user_id=user_id,
            original_filename="result.pdf",
            content_type="application/pdf",
            kind="pdf",
            byte_size=6,
            storage_key=result_key,
            sha256="b" * 64,
            origin="job:compress",
            expires_at=expires_at,
        )
        job = Job(
            id="job-delete-me",
            user_id=user_id,
            operation="compress",
            status="completed",
            input_document_ids=[input_document.id],
            result_document_ids=[result_document.id],
        )
        db.add_all([input_document, result_document, job])
        db.commit()
    finally:
        db.close()

    without_csrf = client.delete("/v1/jobs/job-delete-me")
    assert without_csrf.status_code == 403

    removed = client.delete(
        "/v1/jobs/job-delete-me",
        headers={"X-CSRF-Token": auth["csrf"], "Origin": "http://testserver"},
    )
    assert removed.status_code == 200, removed.text
    assert removed.json() == {"ok": True}

    db = app.state.ctx.session_factory()
    try:
        assert db.get(Job, "job-delete-me") is None
        assert db.get(Document, "result-document") is None
        assert db.get(Document, "input-document") is not None
        deletion = db.scalar(select(StorageDeletion).where(StorageDeletion.storage_key == result_key))
        assert deletion is not None
        assert deletion.status == "completed"
    finally:
        db.close()
    assert app.state.ctx.storage.exists(result_key) is False
    assert app.state.ctx.storage.exists(input_key) is True


def test_remove_job_rejects_active_and_cross_user_jobs(client: TestClient, app) -> None:
    owner = register_and_login(client, "job-owner@example.com")
    db = app.state.ctx.session_factory()
    try:
        db.add(
            Job(
                id="active-job",
                user_id=owner["user"]["id"],
                operation="compress",
                status="processing",
            )
        )
        db.add(
            Job(
                id="private-job",
                user_id=owner["user"]["id"],
                operation="compress",
                status="failed",
            )
        )
        db.commit()
    finally:
        db.close()

    active = client.delete(
        "/v1/jobs/active-job",
        headers={"X-CSRF-Token": owner["csrf"], "Origin": "http://testserver"},
    )
    assert active.status_code == 409

    stranger = register_and_login(client, "job-stranger@example.com")
    forbidden = client.delete(
        "/v1/jobs/private-job",
        headers={"X-CSRF-Token": stranger["csrf"], "Origin": "http://testserver"},
    )
    assert forbidden.status_code == 403

    db = app.state.ctx.session_factory()
    try:
        assert db.get(Job, "active-job") is not None
        assert db.get(Job, "private-job") is not None
    finally:
        db.close()
