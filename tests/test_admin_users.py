from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from docuflow.billing.ledger import CreditService
from docuflow.models import (
    AuditLog,
    CreditLedger,
    CreditTopup,
    Document,
    EmailToken,
    SessionToken,
    StorageDeletion,
    Subscription,
    User,
)
from docuflow.services.auth import AuthService
from tests.conftest import register_and_login
from tests.pdf.conftest import write_text_pdf

SECRET_KEYS = ("password_hash", "token_hash", "csrf_token", "password")


def _promote(client: TestClient, email: str) -> None:
    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = "admin"
        session.commit()
    finally:
        session.close()


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("df_csrf") or "", "Origin": "http://testserver"}


def _login_admin(client: TestClient, email: str = "admin@example.com") -> dict:
    auth = register_and_login(client, email)
    _promote(client, email)
    return auth


def _user_id(client: TestClient, email: str) -> str:
    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        return user.id
    finally:
        session.close()


def _set_created(client: TestClient, email: str, when: datetime) -> None:
    session = client.app.state.ctx.session_factory()
    try:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.created_at = when
        session.commit()
    finally:
        session.close()


def _upload(client: TestClient, path: Path, csrf: str) -> str:
    with path.open("rb") as handle:
        response = client.post(
            "/v1/documents",
            files={"file": (path.name, handle, "application/pdf")},
            headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
        )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _assert_public(payload: dict) -> None:
    assert SECRET_KEYS[0] not in payload
    blob = str(payload)
    for key in SECRET_KEYS:
        assert key not in blob


def test_non_admin_cannot_manage_users(client: TestClient) -> None:
    register_and_login(client, "member@example.com")
    headers = _csrf(client)
    user_id = _user_id(client, "member@example.com")
    calls = [
        client.get("/v1/admin/users"),
        client.get(f"/v1/admin/users/{user_id}"),
        client.patch(f"/v1/admin/users/{user_id}", json={"name": "Nope"}, headers=headers),
        client.post(f"/v1/admin/users/{user_id}/block", headers=headers),
        client.post(f"/v1/admin/users/{user_id}/unblock", headers=headers),
        client.delete(f"/v1/admin/users/{user_id}", headers=headers),
    ]
    assert [response.status_code for response in calls] == [403, 403, 403, 403, 403, 403]


def test_admin_lists_searches_filters_and_paginates_users(client: TestClient) -> None:
    register_and_login(client, "ada@example.com")
    client.post("/v1/auth/logout")
    register_and_login(client, "grace@example.com")
    client.post("/v1/auth/logout")
    register_and_login(client, "needle@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        needle = session.scalar(select(User).where(User.email == "needle@example.com"))
        assert needle is not None
        needle.name = "Unique Needle"
        needle.plan_slug = "pro"
        session.commit()
    finally:
        session.close()
    client.post("/v1/auth/logout")
    _login_admin(client)

    base = datetime(2026, 1, 1, tzinfo=UTC)
    _set_created(client, "ada@example.com", base)
    _set_created(client, "grace@example.com", base + timedelta(days=1))
    _set_created(client, "needle@example.com", base + timedelta(days=2))
    _set_created(client, "admin@example.com", base + timedelta(days=3))

    page = client.get("/v1/admin/users", params={"page": 1, "page_size": 2})
    assert page.status_code == 200, page.text
    payload = page.json()
    assert payload["total"] == 4
    assert payload["page"] == 1
    assert payload["page_size"] == 2
    assert [row["email"] for row in payload["items"]] == ["admin@example.com", "needle@example.com"]
    _assert_public(payload["items"][0])
    assert "credits_balance" in payload["items"][0]
    assert payload["items"][0]["status"] == "active"

    second = client.get("/v1/admin/users", params={"page": 2, "page_size": 2})
    assert [row["email"] for row in second.json()["items"]] == ["grace@example.com", "ada@example.com"]

    by_email = client.get("/v1/admin/users", params={"q": "NEEDLE@"})
    assert by_email.json()["total"] == 1
    assert by_email.json()["items"][0]["email"] == "needle@example.com"

    by_name = client.get("/v1/admin/users", params={"q": "unique needle"})
    assert by_name.json()["total"] == 1

    wildcard = client.get("/v1/admin/users", params={"q": "%"})
    assert wildcard.json()["total"] == 0

    by_plan = client.get("/v1/admin/users", params={"plan": "pro"})
    assert [row["email"] for row in by_plan.json()["items"]] == ["needle@example.com"]

    missing = client.get("/v1/admin/users/does-not-exist")
    assert missing.status_code == 404


def test_admin_views_and_edits_permitted_fields(client: TestClient) -> None:
    register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    session = client.app.state.ctx.session_factory()
    try:
        ada = session.get(User, ada_id)
        assert ada is not None
        ada.email_verified_at = datetime.now(UTC)
        session.commit()
    finally:
        session.close()
    client.post("/v1/auth/logout")
    _login_admin(client)

    detail = client.get(f"/v1/admin/users/{ada_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    _assert_public(body)
    assert body["email"] == "ada@example.com"
    assert body["email_verified"] is True
    assert body["credits_balance"] is not None

    forbidden = client.patch(
        f"/v1/admin/users/{ada_id}",
        json={"name": "Ada Lovelace", "role": "admin"},
        headers=_csrf(client),
    )
    assert forbidden.status_code == 422

    updated = client.patch(
        f"/v1/admin/users/{ada_id}",
        json={"name": "Ada Lovelace", "email": "Ada.New@example.com"},
        headers=_csrf(client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Ada Lovelace"
    assert updated.json()["email"] == "ada.new@example.com"
    assert updated.json()["email_verified"] is False
    assert updated.json()["role"] == "user"

    session = client.app.state.ctx.session_factory()
    try:
        ada = session.get(User, ada_id)
        assert ada is not None
        assert ada.password_hash
        token = session.scalar(select(AuditLog).where(AuditLog.action == "admin.user.updated"))
        assert token is not None
        assert token.resource_type == "user"
        assert token.resource_id == ada_id
        assert token.metadata_json["changes"]["email"]["to"] == "ada.new@example.com"
        assert "password" not in str(token.metadata_json)
        verification = session.scalar(
            select(EmailToken).where(EmailToken.user_id == ada_id, EmailToken.purpose == "verify")
        )
        assert verification is not None
        verify = session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "admin.user.updated")
        )
        assert verify == 1
    finally:
        session.close()

    duplicate = client.patch(
        f"/v1/admin/users/{ada_id}",
        json={"email": "admin@example.com"},
        headers=_csrf(client),
    )
    assert duplicate.status_code == 409

    invalid = client.patch(
        f"/v1/admin/users/{ada_id}",
        json={"name": "A"},
        headers=_csrf(client),
    )
    assert invalid.status_code == 422


def test_csrf_required_for_user_mutations(client: TestClient) -> None:
    register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    client.post("/v1/auth/logout")
    _login_admin(client)
    blocked = client.post(f"/v1/admin/users/{ada_id}/block")
    assert blocked.status_code == 403
    assert "csrf" in blocked.json()["message"].lower()


def test_block_revokes_sessions_and_unblock_requires_new_login(client: TestClient) -> None:
    register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    member_session = client.cookies.get("df_session")
    assert member_session
    client.cookies.clear()
    _login_admin(client)

    blocked = client.post(f"/v1/admin/users/{ada_id}/block", headers=_csrf(client))
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["status"] == "blocked"
    assert blocked.json()["is_active"] is False

    session = client.app.state.ctx.session_factory()
    try:
        tokens = list(session.scalars(select(SessionToken).where(SessionToken.user_id == ada_id)))
        assert tokens
        assert all(token.revoked_at is not None for token in tokens)
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "admin.user.blocked"))
        assert audit is not None
        assert audit.metadata_json["sessions_revoked"] >= 1
    finally:
        session.close()

    client.cookies.clear()
    denied = client.get("/v1/auth/me", headers={"Cookie": f"df_session={member_session}"})
    assert denied.status_code == 401
    login = client.post("/v1/auth/login", json={"email": "ada@example.com", "password": "super-secret-1"})
    assert login.status_code == 401

    client.cookies.clear()
    _login_admin(client, "admin@example.com")
    again = client.post(f"/v1/admin/users/{ada_id}/block", headers=_csrf(client))
    assert again.status_code == 409

    restored = client.post(f"/v1/admin/users/{ada_id}/unblock", headers=_csrf(client))
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "active"

    session = client.app.state.ctx.session_factory()
    try:
        tokens = list(session.scalars(select(SessionToken).where(SessionToken.user_id == ada_id)))
        assert all(token.revoked_at is not None for token in tokens)
    finally:
        session.close()

    client.cookies.clear()
    still_denied = client.get("/v1/auth/me", headers={"Cookie": f"df_session={member_session}"})
    assert still_denied.status_code == 401
    relogin = client.post("/v1/auth/login", json={"email": "ada@example.com", "password": "super-secret-1"})
    assert relogin.status_code == 200
    assert client.get("/v1/auth/me").status_code == 200


def test_inactive_and_deleted_sessions_are_rejected_without_relying_on_login(client: TestClient) -> None:
    register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    raw = client.cookies.get("df_session")
    assert raw
    settings = client.app.state.ctx.settings
    db = client.app.state.ctx.session_factory()
    try:
        user = db.get(User, ada_id)
        assert user is not None
        user.is_active = False
        db.commit()
        auth = AuthService(db, settings, client.app.state.ctx.email)
        assert auth.user_from_session(raw) is None
        token = db.scalar(select(SessionToken).where(SessionToken.user_id == ada_id))
        assert token is not None
        assert token.revoked_at is None
        denied = client.get("/v1/auth/me")
        assert denied.status_code == 401

        user.is_active = True
        user.deleted_at = datetime.now(UTC)
        db.commit()
        assert auth.user_from_session(raw) is None
        assert client.get("/v1/auth/me").status_code == 401
    finally:
        db.close()


def test_admin_cannot_disable_self_or_the_last_administrator(client: TestClient) -> None:
    _login_admin(client, "solo@example.com")
    solo_id = _user_id(client, "solo@example.com")
    last_block = client.post(f"/v1/admin/users/{solo_id}/block", headers=_csrf(client))
    assert last_block.status_code == 409
    assert "last active administrator" in last_block.json()["message"].lower()
    last_delete = client.delete(f"/v1/admin/users/{solo_id}", headers=_csrf(client))
    assert last_delete.status_code == 409
    assert "last active administrator" in last_delete.json()["message"].lower()

    client.post("/v1/auth/logout")
    register_and_login(client, "second@example.com")
    _promote(client, "second@example.com")
    second_id = _user_id(client, "second@example.com")
    self_block = client.post(f"/v1/admin/users/{second_id}/block", headers=_csrf(client))
    assert self_block.status_code == 409
    assert "your own account" in self_block.json()["message"].lower()
    self_delete = client.delete(f"/v1/admin/users/{second_id}", headers=_csrf(client))
    assert self_delete.status_code == 409
    assert "your own account" in self_delete.json()["message"].lower()

    blocked = client.post(f"/v1/admin/users/{solo_id}/block", headers=_csrf(client))
    assert blocked.status_code == 200, blocked.text
    client.post("/v1/auth/logout")
    login = client.post("/v1/auth/login", json={"email": "solo@example.com", "password": "super-secret-1"})
    assert login.status_code == 401


def test_soft_delete_preserves_financial_records_and_is_idempotent(client: TestClient, tmp_path: Path) -> None:
    auth = register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    doc_id = _upload(client, write_text_pdf(tmp_path / "keep.pdf", ["page"]), auth["csrf"])
    session = client.app.state.ctx.session_factory()
    try:
        user = session.get(User, ada_id)
        assert user is not None
        CreditService(session).grant(user, 25, reason="test grant", idempotency_key=f"grant-test:{ada_id}")
        session.add(
            CreditTopup(
                user_id=ada_id,
                package_id="pack",
                package_name="Pack",
                credits=25,
                method="bank_transfer",
                currency="IDR",
                amount_minor=1000,
                reference="DFADMIN1",
                status="paid",
            )
        )
        session.add(Subscription(user_id=ada_id, plan_slug="free", status="active", provider="manual"))
        session.commit()
        ledger_before = session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.user_id == ada_id)
        )
        topup_before = session.scalar(
            select(func.count()).select_from(CreditTopup).where(CreditTopup.user_id == ada_id)
        )
    finally:
        session.close()

    client.post("/v1/auth/logout")
    _login_admin(client)
    deleted = client.delete(f"/v1/admin/users/{ada_id}", headers=_csrf(client))
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "deleted"
    assert deleted.json()["is_active"] is False
    assert deleted.json()["email"] == "ada@example.com"
    deleted_at = deleted.json()["deleted_at"]
    assert deleted_at

    session = client.app.state.ctx.session_factory()
    try:
        user = session.get(User, ada_id)
        assert user is not None
        assert user.deleted_at is not None
        assert user.password_hash
        document = session.get(Document, doc_id)
        assert document is not None
        assert document.deleted_at is not None
        queued = session.scalar(
            select(func.count()).select_from(StorageDeletion).where(StorageDeletion.document_id == doc_id)
        )
        assert queued == 1
        ledger_after = session.scalar(
            select(func.count()).select_from(CreditLedger).where(CreditLedger.user_id == ada_id)
        )
        topup_after = session.scalar(select(func.count()).select_from(CreditTopup).where(CreditTopup.user_id == ada_id))
        subscription = session.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == ada_id)
        )
        assert ledger_after == ledger_before
        assert ledger_after >= 1
        assert topup_after == topup_before == 1
        assert subscription == 1
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "admin.user.deleted"))
        assert audit is not None
        assert audit.user_id == _user_id(client, "admin@example.com")
    finally:
        session.close()

    repeated = client.delete(f"/v1/admin/users/{ada_id}", headers=_csrf(client))
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["deleted_at"] == deleted_at
    session = client.app.state.ctx.session_factory()
    try:
        audits = session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "admin.user.deleted")
        )
        assert audits == 1
        queued = session.scalar(
            select(func.count()).select_from(StorageDeletion).where(StorageDeletion.document_id == doc_id)
        )
        assert queued == 1
    finally:
        session.close()

    client.cookies.clear()
    login = client.post("/v1/auth/login", json={"email": "ada@example.com", "password": "super-secret-1"})
    assert login.status_code == 401

    client.cookies.clear()
    _login_admin(client)
    edit = client.patch(f"/v1/admin/users/{ada_id}", json={"name": "Gone"}, headers=_csrf(client))
    assert edit.status_code == 409
    blocked = client.post(f"/v1/admin/users/{ada_id}/block", headers=_csrf(client))
    assert blocked.status_code == 409

    listed = client.get("/v1/admin/users", params={"status": "deleted", "q": "ada@example.com"})
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["status"] == "deleted"


def test_block_preserves_documents(client: TestClient, tmp_path: Path) -> None:
    auth = register_and_login(client, "ada@example.com")
    ada_id = _user_id(client, "ada@example.com")
    doc_id = _upload(client, write_text_pdf(tmp_path / "stay.pdf", ["stay"]), auth["csrf"])
    client.post("/v1/auth/logout")
    _login_admin(client)
    blocked = client.post(f"/v1/admin/users/{ada_id}/block", headers=_csrf(client))
    assert blocked.status_code == 200, blocked.text
    session = client.app.state.ctx.session_factory()
    try:
        document = session.get(Document, doc_id)
        assert document is not None
        assert document.deleted_at is None
        user = session.get(User, ada_id)
        assert user is not None
        assert user.is_active is False
    finally:
        session.close()
