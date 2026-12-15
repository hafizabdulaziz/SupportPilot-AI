"""Structured logging, request correlation and safe log redaction.

Log records never intentionally include secrets; the redaction filter is a
defense-in-depth layer for accidental token/password/JWT values in messages
or exception text. Request ids are validated before being trusted.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

REQUEST_ID_HEADER = "X-Request-ID"

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,64}$")
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


def sanitize_request_id(value: Optional[str]) -> Optional[str]:
    """Returns a safe client-supplied request id or None (never trusts raw input)."""
    if not value:
        return None
    candidate = value.strip()
    if not _REQUEST_ID_RE.match(candidate):
        return None
    return candidate


def new_request_id() -> str:
    return uuid.uuid4().hex


_REDACTION_PATTERNS = (
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;\"']+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|"
            r"refresh[_-]?token|signing[_-]?secret)"
            r"(\s*[=:]\s*)[^\s,;&\"']+"
        ),
        r"\1\2[REDACTED]",
    ),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        "[REDACTED_JWT]",
    ),
    (re.compile(r"\bsha256=[0-9a-f]{64}\b", re.IGNORECASE), "sha256=[REDACTED]"),
)


def redact_sensitive(value: str) -> str:
    text = value
    for pattern, replacement in _REDACTION_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RequestIdFilter(logging.Filter):
    """Adds the current request id to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RedactionFilter(logging.Filter):
    """Redacts common secret shapes from the rendered log message."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        record.msg = redact_sensitive(message)
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line with stable fields for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class SafeTextFormatter(logging.Formatter):
    """Human-readable development format with final-string redaction."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_sensitive(super().format(record))


def configure_logging(level: str = "INFO", log_format: str = "text") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactionFilter())
    if (log_format or "text").strip().lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            SafeTextFormatter(
                "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"
            )
        )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, (level or "INFO").strip().upper(), logging.INFO))
