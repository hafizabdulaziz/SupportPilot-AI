"""SMTP email delivery with an honest not-configured failure.

The deployment owner supplies SMTP settings through environment variables.
There is no paid provider and no mock fallback: if SMTP is missing the caller
receives :class:`EmailNotConfiguredError` and the API reports it clearly.

SMTP submission is not a delivery guarantee: a server can accept a message
and later bounce it asynchronously (for example when the recipient mailbox
does not exist). Only synchronous SMTP failures are reported by this layer.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from html import escape
from typing import Optional, Tuple

from app.config import Settings, settings as app_settings
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError

logger = logging.getLogger(__name__)

VERIFICATION_SUBJECT = "Your SupportPilot verification code"

# Single source of truth for the visible sender name on every outbound
# customer email. The configured sender address is preserved separately.
SENDER_DISPLAY_NAME = "SupportPilot"


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    # Optional HTML alternative; when present the message is sent as
    # multipart/alternative so every client picks the best representation.
    html: Optional[str] = None


def _build_mime(
    message: EmailMessage, *, sender: str, recipient: str
) -> MIMEBase:
    """Builds a plain-text message, or multipart/alternative with HTML."""
    mime: MIMEBase
    if message.html:
        mime = MIMEMultipart("alternative")
        mime.attach(MIMEText(message.text, "plain", "utf-8"))
        mime.attach(MIMEText(message.html, "html", "utf-8"))
    else:
        mime = MIMEText(message.text, "plain", "utf-8")
    mime["Subject"] = message.subject
    # Keep the operator-configured address, but standardize the visible name:
    # From: SupportPilot <configured-sender@example.com>
    mime["From"] = formataddr((SENDER_DISPLAY_NAME, sender))
    mime["To"] = recipient
    # RFC 5322 originator headers. Missing Date/Message-ID headers make
    # automated messages look malformed and can trigger spam filtering.
    mime["Date"] = formatdate(localtime=False)
    sender_address = parseaddr(sender)[1] or sender
    sender_domain = (
        sender_address.rsplit("@", 1)[1] if "@" in sender_address else None
    )
    mime["Message-ID"] = make_msgid(domain=sender_domain)
    return mime


def _smtp_password_for(config: Settings) -> str:
    """Returns the SMTP password in the form the provider expects.

    Gmail displays App Passwords as four groups of four characters separated
    by spaces. Google accepts either form, but normalizing the displayed spaces
    for Gmail avoids providers/proxies that reject whitespace in AUTH secrets.
    Other providers keep their password byte-for-byte.
    """
    password = config.smtp_password or ""
    host = (config.smtp_host or "").strip().lower()
    if host == "smtp.gmail.com" and " " in password:
        compact = password.replace(" ", "")
        if len(compact) == 16 and compact.isalnum():
            return compact
    return password


def _clean_name(full_name: Optional[str]) -> str:
    """Collapses customer-provided whitespace; empty means no usable name."""
    return " ".join((full_name or "").split())


def render_verification_email(
    *, full_name: Optional[str], code: str, ttl_minutes: int
) -> Tuple[str, str]:
    """Renders the verification email as (plain text, HTML).

    The name is customer-provided, so it is HTML-escaped before interpolation.
    The code is generated from digits and the TTL is an int, but both are
    escaped/cast as defense in depth.
    """
    name = _clean_name(full_name)
    has_name = bool(name)
    text_greeting = f"Hi {name}," if has_name else "Welcome to SupportPilot."
    html_greeting = (
        f"Hi {escape(name)},"
        if has_name
        else "Welcome to SupportPilot."
    )
    safe_code = escape(str(code))
    expiry = f"{int(ttl_minutes)} minutes"
    security_notice = (
        "If you did not request this code, you can ignore this email. "
        "Someone may have entered your email address by mistake, and no "
        "account is created until the code is used."
    )

    text = (
        f"{text_greeting}\n\n"
        f"Your SupportPilot verification code is: {code}\n\n"
        f"It expires in {expiry} and can be used once.\n\n"
        f"{security_notice}\n"
    )

    html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{VERIFICATION_SUBJECT}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#f4f6f8;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
           style="background-color:#f4f6f8;padding:24px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                 style="max-width:560px;background-color:#ffffff;border-radius:8px;
                        padding:32px;font-family:Arial,Helvetica,sans-serif;
                        color:#1f2933;">
            <tr>
              <td style="font-size:20px;font-weight:bold;padding-bottom:16px;">
                SupportPilot
              </td>
            </tr>
            <tr>
              <td style="font-size:16px;line-height:24px;">{html_greeting}</td>
            </tr>
            <tr>
              <td style="font-size:16px;line-height:24px;padding-top:12px;">
                Use this code to verify your email address:
              </td>
            </tr>
            <tr>
              <td style="font-size:32px;letter-spacing:8px;font-weight:bold;
                         padding:20px 0;color:#0b5fff;">{safe_code}</td>
            </tr>
            <tr>
              <td style="font-size:16px;line-height:24px;">
                It expires in {expiry} and can be used once.
              </td>
            </tr>
            <tr>
              <td style="font-size:14px;line-height:22px;color:#52606d;
                         padding-top:20px;">
                {security_notice}
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""
    return text, html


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

        mime = _build_mime(message, sender=sender, recipient=recipient)

        host = self.config.smtp_host.strip()
        port = int(self.config.smtp_port)
        timeout = float(self.config.smtp_timeout_seconds)
        password = _smtp_password_for(self.config)
        client = None
        try:
            if self.config.smtp_use_ssl:
                client = smtplib.SMTP_SSL(host, port, timeout=timeout)
            else:
                client = smtplib.SMTP(host, port, timeout=timeout)
            if self.config.smtp_use_tls and not self.config.smtp_use_ssl:
                client.starttls(context=ssl.create_default_context())
            if self.config.smtp_username:
                client.login(self.config.smtp_username, password)
            refused = client.sendmail(sender, [recipient], mime.as_string())
            if refused:
                # Some servers return refused recipients instead of raising.
                # Never report submission success when any recipient failed.
                raise smtplib.SMTPRecipientsRefused(refused)
        except (smtplib.SMTPException, OSError) as exc:
            # Never log credentials, the OTP, recipient address or upstream body.
            smtp_code = getattr(exc, "smtp_code", None)
            logger.error(
                "email.delivery.failed error=%s smtp_code=%s",
                type(exc).__name__,
                smtp_code if isinstance(smtp_code, int) else "none",
            )
            raise EmailDeliveryError(
                "The verification email could not be delivered. Please try again later."
            ) from exc
        finally:
            if client is not None:
                try:
                    client.quit()
                except (smtplib.SMTPException, OSError):
                    # The message was already accepted or the failure was
                    # already reported; a broken QUIT must not mask either.
                    try:
                        client.close()
                    except OSError:
                        pass
        # The SMTP server accepted the message for delivery. This is not proof
        # that it reached the recipient's inbox; asynchronous bounces happen
        # after this function returns.
        logger.info("email.delivery.accepted")

    def send_verification_code(
        self,
        to_email: str,
        code: str,
        *,
        ttl_minutes: int,
        full_name: Optional[str] = None,
    ) -> None:
        text, html = render_verification_email(
            full_name=full_name, code=code, ttl_minutes=ttl_minutes
        )
        self.send(
            EmailMessage(
                to=to_email,
                subject=VERIFICATION_SUBJECT,
                text=text,
                html=html,
            )
        )


email_service = EmailService()
