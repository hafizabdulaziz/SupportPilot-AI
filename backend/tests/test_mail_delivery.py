"""SMTP delivery boundary.

The Mailpit check is opt-in because it needs a local container:

    docker compose --env-file deploy/.env --profile mail-testing up -d mailpit
    SUPPORTPILOT_TEST_MAILPIT=1 python -m pytest tests/test_mail_delivery.py -q

The unconfigured case runs in the default suite and proves there is no fake
success when SMTP settings are missing.
"""

from __future__ import annotations

import os

import pytest
import requests

from app.config import Settings
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError
from app.mail.service import EmailMessage, EmailService

_MAILPIT_URL = os.environ.get("SUPPORTPILOT_MAILPIT_URL", "http://127.0.0.1:8025")
_MAILPIT_SMTP_PORT = int(os.environ.get("SUPPORTPILOT_MAILPIT_SMTP_PORT", "1025"))


def test_email_service_fails_honestly_when_not_configured():
    service = EmailService(Settings(smtp_host="", smtp_from_email=""))
    assert service.is_configured() is False
    with pytest.raises(EmailNotConfiguredError):
        service.send(
            EmailMessage(to="customer@example.com", subject="x", text="y")
        )


def test_email_service_rejects_an_invalid_sender_without_connecting():
    service = EmailService(Settings(smtp_host="127.0.0.1", smtp_from_email="not-an-email"))
    with pytest.raises(EmailDeliveryError):
        service.send(EmailMessage(to="customer@example.com", subject="x", text="y"))


@pytest.mark.skipif(
    os.environ.get("SUPPORTPILOT_TEST_MAILPIT") != "1",
    reason="Set SUPPORTPILOT_TEST_MAILPIT=1 with a local Mailpit container.",
)
def test_smtp_delivery_reaches_mailpit():
    service = EmailService(
        Settings(
            smtp_host="127.0.0.1",
            smtp_port=_MAILPIT_SMTP_PORT,
            smtp_from_email="supportpilot@example.test",
            smtp_use_tls=False,
            smtp_use_ssl=False,
            smtp_username="",
            smtp_password="",
        )
    )
    subject = "SupportPilot Mailpit delivery test"
    service.send(
        EmailMessage(
            to="customer@example.com",
            subject=subject,
            text="Verification code 123456 (test message, not a real code).",
        )
    )
    response = requests.get(f"{_MAILPIT_URL}/api/v1/messages", timeout=5)
    response.raise_for_status()
    messages = response.json().get("messages") or []
    assert any(message.get("Subject") == subject for message in messages)
