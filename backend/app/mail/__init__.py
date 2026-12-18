"""Outbound transactional email (SMTP only; no paid provider)."""

from app.mail.errors import (
    EmailDeliveryError,
    EmailNotConfiguredError,
)
from app.mail.service import EmailMessage, EmailService, email_service

__all__ = [
    "EmailDeliveryError",
    "EmailMessage",
    "EmailNotConfiguredError",
    "EmailService",
    "email_service",
]
