from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from docuflow.config import Settings

logger = logging.getLogger("docuflow.email")


class EmailBackend:
    def send(self, *, to: str, subject: str, body: str) -> None:
        raise NotImplementedError


class ConsoleEmailBackend(EmailBackend):
    def send(self, *, to: str, subject: str, body: str) -> None:
        logger.info("email_queued to=%s subject=%s", to, subject)
        print(f"[docuflow-email] to={to}\nsubject={subject}\n{body}\n")


class SMTPEmailBackend(EmailBackend):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, *, to: str, subject: str, body: str) -> None:
        if not self.settings.smtp_host:
            raise RuntimeError("SMTP_HOST is not configured.")
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        password = self.settings.reveal_secret(self.settings.smtp_password)
        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if self.settings.smtp_username and password:
                smtp.login(self.settings.smtp_username, password)
            smtp.send_message(message)


class ResendEmailBackend(EmailBackend):
    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    def send(self, *, to: str, subject: str, body: str) -> None:
        api_key = self.settings.reveal_secret(self.settings.resend_api_key)
        sender = (self.settings.resend_from or "").strip()
        if not api_key:
            raise RuntimeError("RESEND_API_KEY is not configured.")
        if not sender:
            raise RuntimeError("RESEND_FROM is not configured.")

        try:
            with httpx.Client(
                timeout=self.settings.resend_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = client.post(
                    f"{self.settings.resend_api_url.rstrip('/')}/emails",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": sender,
                        "to": [to],
                        "subject": subject,
                        "text": body,
                    },
                )
        except httpx.HTTPError:
            raise RuntimeError("Resend email request failed.") from None
        if not response.is_success:
            logger.warning("resend_email_rejected status=%s", response.status_code)
            raise RuntimeError(f"Resend rejected the email request with status {response.status_code}.")


def build_email_backend(settings: Settings) -> EmailBackend:
    if settings.email_backend == "smtp":
        return SMTPEmailBackend(settings)
    if settings.email_backend == "resend":
        return ResendEmailBackend(settings)
    return ConsoleEmailBackend()
