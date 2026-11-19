from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from docuflow.config import Settings
from docuflow.email.backend import ResendEmailBackend, build_email_backend


def _resend_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "email_backend": "resend",
        "resend_api_key": SecretStr("re_test_secret"),
        "resend_from": "DocuFlow AI <operations@example.com>",
        "resend_api_url": "https://api.resend.test",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_resend_backend_sends_plain_text_email_without_exposing_key() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["Authorization"]
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "email_123"})

    backend = ResendEmailBackend(_resend_settings(), transport=httpx.MockTransport(handler))
    backend.send(
        to="user@example.com",
        subject="Verify your DocuFlow AI email",
        body="Confirm your email address.",
    )

    assert captured == {
        "url": "https://api.resend.test/emails",
        "authorization": "Bearer re_test_secret",
        "payload": {
            "from": "DocuFlow AI <operations@example.com>",
            "to": ["user@example.com"],
            "subject": "Verify your DocuFlow AI email",
            "text": "Confirm your email address.",
        },
    }


def test_resend_backend_raises_sanitized_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"message": "invalid sender"})

    backend = ResendEmailBackend(_resend_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError, match="status 422") as caught:
        backend.send(to="user@example.com", subject="Subject", body="Body")
    assert "re_test_secret" not in str(caught.value)
    assert "invalid sender" not in str(caught.value)


def test_build_email_backend_selects_resend() -> None:
    assert isinstance(build_email_backend(_resend_settings()), ResendEmailBackend)
