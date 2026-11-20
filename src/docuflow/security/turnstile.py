from __future__ import annotations

import logging

import httpx
from starlette.requests import Request

from docuflow.config import Settings
from docuflow.exceptions import AuthorizationError

logger = logging.getLogger("docuflow.turnstile")

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN_LENGTH = 2048
SITEVERIFY_TIMEOUT_SECONDS = 10.0


def remoteip_from_request(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    client = request.client
    if client is not None and client.host:
        return client.host
    return None


def verify_turnstile_token(
    settings: Settings,
    token: str | None,
    *,
    expected_action: str,
    remoteip: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> None:
    secret = settings.reveal_secret(settings.turnstile_secret)
    if not secret:
        return
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        raise AuthorizationError("forbidden")
    hostnames = settings.turnstile_hostname_allowlist()
    if not hostnames:
        raise AuthorizationError("forbidden")

    payload: dict[str, str] = {"secret": secret, "response": token}
    if remoteip:
        payload["remoteip"] = remoteip
    try:
        with httpx.Client(timeout=SITEVERIFY_TIMEOUT_SECONDS, transport=transport) as client:
            response = client.post(
                SITEVERIFY_URL,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=payload,
            )
    except httpx.HTTPError:
        logger.warning("turnstile_siteverify_unreachable")
        raise AuthorizationError("forbidden") from None
    if not response.is_success:
        logger.warning("turnstile_siteverify_http status=%s", response.status_code)
        raise AuthorizationError("forbidden")
    try:
        result = response.json()
    except ValueError:
        raise AuthorizationError("forbidden") from None
    if not isinstance(result, dict):
        raise AuthorizationError("forbidden")
    hostname = result.get("hostname")
    if (
        result.get("success") is not True
        or result.get("action") != expected_action
        or not isinstance(hostname, str)
        or hostname.lower() not in hostnames
    ):
        logger.warning("turnstile_siteverify_rejected codes=%s", result.get("error-codes"))
        raise AuthorizationError("forbidden")
