"""SMTP email delivery with an honest not-configured failure.

The deployment owner supplies SMTP settings through environment variables.
There is no paid provider and no mock fallback: if SMTP is missing the caller
receives :class:`EmailNotConfiguredError` and the API reports it clearly.
"""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.mime.text import MIMEText
from typing import Optional

from app.config import Settings, settings as app_settings
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str


class EmailService:
    def __init__(self, config: Optional[Settings] = None) -> None:
        self.config = config or app_settings

    def is_configured(self) -> bool:
        return bool(
            (self.config.smtp_host or "").strip()
            and (self.config.smtp_from_email or "").strip()
        )

    def send(self, message: EmailMessage) -> None:
        if not self.is_configured():
            raise EmailNotConfiguredError()
        recipient = (message.to or "").strip()
        if not recipient or "@" not in recipient:
            raise EmailDeliveryError("A valid recipient address is required.")
        sender = self.config.smtp_from_email.strip()
        if "@" not in sender:
            raise EmailDeliveryError(
                "The sender address is not configured correctly."
            )

        mime = MIMEText(message.text, "plain", "utf-8")
        mime["Subject"] = message.subject
        mime["From"] = sender
        mime["To"] = recipient

        host = self.config.smtp_host.strip()
        port = int(self.config.smtp_port)
        timeout = float(self.config.smtp_timeout_seconds)
        try:
            if self.config.smtp_use_ssl:
                client = smtplib.SMTP_SSL(host, port, timeout=timeout)
            else:
                client = smtplib.SMTP(host, port, timeout=timeout)
            try:
                if self.config.smtp_use_tls and not self.config.smtp_use_ssl:
                    client.starttls()
                if self.config.smtp_username:
                    client.login(
                        self.config.smtp_username, self.config.smtp_password
                    )
                client.sendmail(
                    sender, [recipient], mime.as_string()
                )
            finally:
                try:
                    client.quit()
                except smtplib.SMTPException:
                    client.close()
        except (smtplib.SMTPException, OSError) as exc:
            # Never log credentials, the OTP or the upstream response body.
            logger.error("email.delivery.failed error=%s", type(exc).__name__)
            raise EmailDeliveryError(
                "The verification email could not be delivered. Please try again later."
            ) from exc
        logger.info("email.delivery.sent")

    def send_verification_code(
        self, to_email: str, code: str, *, ttl_minutes: int
    ) -> None:
        self.send(
            EmailMessage(
                to=to_email,
                subject="Your SupportPilot verification code",
                text=(
                    "Welcome to SupportPilot.\n\n"
                    f"Your email verification code is: {code}\n\n"
                    f"It expires in {ttl_minutes} minutes and can be used once. "
                    "If you did not create an account, you can ignore this email."
                ),
            )
        )


email_service = EmailService()
