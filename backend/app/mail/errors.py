"""Safe email-delivery errors.

Messages are user-facing and never contain SMTP credentials, the OTP or the
upstream server response.
"""

from __future__ import annotations


class EmailDeliveryError(Exception):
    """Email could not be delivered for an operational reason."""


class EmailNotConfiguredError(EmailDeliveryError):
    """SMTP is not configured in this deployment."""

    def __init__(self) -> None:
        super().__init__(
            "Email delivery is not configured. An administrator must set the "
            "SMTP settings before account verification emails can be sent."
        )
