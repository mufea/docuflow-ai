from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from docuflow.config import Settings
from docuflow.db import Base
from docuflow.exceptions import AuthorizationError
from docuflow.main import create_app
from docuflow.security.turnstile import SITEVERIFY_URL, verify_turnstile_token


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "env": "test",
        "secret_key": "test-secret-key-please-change",
        "turnstile_secret": SecretStr("turnstile-test-secret"),
        "turnstile_hostnames": "app.example.com",
        "public_web_url": "https://app.example.com",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _siteverify(body: dict[str, object], status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == SITEVERIFY_URL
        assert request.headers["content-type"] == "application/x-www-form-urlencoded"
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


def test_verify_accepts_matching_action_and_hostname() -> None:
    verify_turnstile_token(
        _settings(),
        "fresh-token",
        expected_action="login",
        remoteip="203.0.113.10",
        transport=_siteverify({"success": True, "action": "login", "hostname": "app.example.com"}),
    )


def test_verify_skips_when_secret_is_missing() -> None:
    verify_turnstile_token(
        _settings(turnstile_secret=None),
        None,
        expected_action="login",
        transport=_siteverify({"success": False}),
    )


def test_verify_rejects_missing_token_when_secret_is_set() -> None:
    with pytest.raises(AuthorizationError):
        verify_turnstile_token(_settings(), None, expected_action="login")


def test_verify_rejects_oversized_token() -> None:
    with pytest.raises(AuthorizationError):
        verify_turnstile_token(_settings(), "x" * 2049, expected_action="login")


def test_verify_rejects_wrong_action() -> None:
    with pytest.raises(AuthorizationError):
        verify_turnstile_token(
            _settings(),
            "fresh-token",
            expected_action="login",
            transport=_siteverify({"success": True, "action": "register", "hostname": "app.example.com"}),
        )


def test_verify_rejects_unlisted_hostname() -> None:
    with pytest.raises(AuthorizationError):
        verify_turnstile_token(
            _settings(),
            "fresh-token",
            expected_action="login",
            transport=_siteverify({"success": True, "action": "login", "hostname": "evil.example"}),
        )


def test_verify_rejects_siteverify_http_error() -> None:
    with pytest.raises(AuthorizationError):
        verify_turnstile_token(
            _settings(),
            "fresh-token",
            expected_action="login",
            transport=_siteverify({"success": True}, status=500),
        )


def test_verify_rejects_network_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable")

    with pytest.raises(AuthorizationError):
        verify_turnstile_token(
            _settings(),
            "fresh-token",
            expected_action="login",
            transport=httpx.MockTransport(handler),
        )


def test_production_hostname_allowlist_strips_localhost() -> None:
    settings = _settings(
        env="production",
        turnstile_hostnames="localhost,127.0.0.1,app.example.com",
        public_web_url="https://app.example.com",
        secret_key="production-secret-key-32-chars-min",
        database_url="postgresql+psycopg://docuflow:x@db:5432/docuflow",
        storage_backend="s3",
        s3_bucket="docuflow-documents",
        s3_access_key_id=SecretStr("testid"),
        s3_secret_access_key=SecretStr("testsecret"),
    )
    assert settings.turnstile_hostname_allowlist() == {"app.example.com"}


def test_login_and_register_require_turnstile_when_secret_is_set(tmp_path, monkeypatch) -> None:
    settings = Settings(
        env="test",
        secret_key="test-secret-key-please-change",
        database_url=f"sqlite+pysqlite:///{tmp_path / 'turnstile.db'}",
        storage_backend="filesystem",
        storage_local_path=str(tmp_path / "storage"),
        job_broker="inline",
        ai_provider="mock",
        cookie_secure=False,
        cors_origins="http://testserver",
        public_web_url="http://testserver",
        turnstile_secret=SecretStr("turnstile-test-secret"),
        turnstile_hostnames="testserver",
        cleanup_interval_seconds=0,
    )
    calls: list[str] = []

    def fake_verify(_settings, token, *, expected_action, remoteip=None, transport=None) -> None:
        calls.append(expected_action)
        if token != f"ok-{expected_action}":
            raise AuthorizationError("forbidden")

    monkeypatch.setattr("docuflow.api.routes.auth.verify_turnstile_token", fake_verify)
    application = create_app(settings)
    try:
        with TestClient(application) as client:
            denied_register = client.post(
                "/v1/auth/register",
                json={"email": "ada@example.com", "password": "super-secret-1", "name": "Ada"},
            )
            assert denied_register.status_code == 403
            created = client.post(
                "/v1/auth/register",
                json={
                    "email": "ada@example.com",
                    "password": "super-secret-1",
                    "name": "Ada",
                    "cf-turnstile-response": "ok-register",
                },
            )
            assert created.status_code == 200
            denied_login = client.post(
                "/v1/auth/login",
                json={"email": "ada@example.com", "password": "super-secret-1"},
            )
            assert denied_login.status_code == 403
            login = client.post(
                "/v1/auth/login",
                json={
                    "email": "ada@example.com",
                    "password": "super-secret-1",
                    "cf-turnstile-response": "ok-login",
                },
            )
            assert login.status_code == 200
    finally:
        Base.metadata.drop_all(application.state.engine)
    assert calls == ["register", "register", "login", "login"]
