"""SMTP delivery boundary.

The Mailpit check is opt-in because it needs a local container:

    docker compose --env-file deploy/.env --profile mail-testing up -d mailpit
    SUPPORTPILOT_TEST_MAILPIT=1 python -m pytest tests/test_mail_delivery.py -q

The unconfigured case runs in the default suite and proves there is no fake
success when SMTP settings are missing.
"""

from __future__ import annotations

import os
from email.parser import Parser
from email.utils import parseaddr

import pytest
import requests

from app.config import Settings
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError
from app.mail.service import (
    SENDER_DISPLAY_NAME,
    VERIFICATION_SUBJECT,
    EmailMessage,
    EmailService,
    _build_mime,
    render_verification_email,
)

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


def test_verification_email_personalizes_the_greeting_and_keeps_code_details():
    text, html = render_verification_email(
        full_name="Abdul Aziz", code="123456", ttl_minutes=15
    )
    assert text.startswith("Hi Abdul Aziz,")
    assert "Hi Abdul Aziz," in html
    for body in (text, html):
        assert "123456" in body
        assert "15 minutes" in body
        assert "used once" in body
        assert "did not request this code" in body


def test_verification_email_escapes_customer_name_in_html():
    name = '<script>alert("x")</script>'
    text, html = render_verification_email(
        full_name=name, code="123456", ttl_minutes=15
    )
    # Plain text keeps the literal name; HTML never contains the raw markup.
    assert name in text
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "&quot;x&quot;" in html


@pytest.mark.parametrize("missing_name", [None, "", "   "])
def test_verification_email_falls_back_when_name_is_missing(missing_name):
    text, html = render_verification_email(
        full_name=missing_name, code="123456", ttl_minutes=15
    )
    assert text.startswith("Welcome to SupportPilot.")
    assert "Welcome to SupportPilot." in html
    assert "Hi ," not in text
    assert "Hi ," not in html
    assert "123456" in text and "123456" in html
    assert "15 minutes" in text and "15 minutes" in html


def test_verification_message_is_multipart_with_text_and_html(monkeypatch):
    service = EmailService(
        Settings(smtp_host="smtp.example.com", smtp_from_email="support@example.com")
    )
    sent = []
    monkeypatch.setattr(service, "send", sent.append)

    service.send_verification_code(
        "customer@example.com", "123456", ttl_minutes=15, full_name="Abdul Aziz"
    )

    message = sent[0]
    assert message.subject == VERIFICATION_SUBJECT
    assert "Hi Abdul Aziz," in message.text
    assert message.html and "Hi Abdul Aziz," in message.html

    mime = _build_mime(
        message, sender="support@example.com", recipient="customer@example.com"
    )
    assert mime.get_content_type() == "multipart/alternative"
    parts = mime.get_payload()
    assert [part.get_content_type() for part in parts] == ["text/plain", "text/html"]
    assert parseaddr(mime["From"]) == ("SupportPilot", "support@example.com")
    assert "Customer Pilot" not in str(mime["From"])


def test_from_header_uses_supportpilot_display_name_and_preserves_sender_address():
    assert SENDER_DISPLAY_NAME == "SupportPilot"
    mime = _build_mime(
        EmailMessage(to="customer@example.com", subject="x", text="y"),
        sender="billing@support.example",
        recipient="customer@example.com",
    )
    display_name, address = parseaddr(mime["From"])
    assert display_name == "SupportPilot"
    assert address == "billing@support.example"


def test_smtp_send_uses_centralized_sender_header(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            captured["host"] = host
            captured["port"] = port

        def starttls(self):
            captured["starttls"] = True

        def login(self, username, password):
            captured["login"] = username

        def sendmail(self, sender, recipients, message):
            captured["envelope_sender"] = sender
            captured["recipients"] = recipients
            captured["message"] = message

        def quit(self):
            captured["quit"] = True

        def close(self):
            pass

    monkeypatch.setattr("app.mail.service.smtplib.SMTP", FakeSMTP)
    service = EmailService(
        Settings(
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_username="smtp-user",
            smtp_password="smtp-pass",
            smtp_from_email="support@example.com",
            smtp_use_tls=True,
            smtp_use_ssl=False,
        )
    )
    service.send(
        EmailMessage(to="customer@example.com", subject="Subject", text="Body")
    )

    parsed = Parser().parsestr(captured["message"])
    assert parseaddr(parsed["From"]) == ("SupportPilot", "support@example.com")
    assert captured["envelope_sender"] == "support@example.com"
    assert captured["recipients"] == ["customer@example.com"]
    assert captured["starttls"] is True
    assert captured["quit"] is True


def test_plain_text_only_message_stays_single_part():
    mime = _build_mime(
        EmailMessage(to="customer@example.com", subject="x", text="y"),
        sender="support@example.com",
        recipient="customer@example.com",
    )
    assert mime.get_content_type() == "text/plain"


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
