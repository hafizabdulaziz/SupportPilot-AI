"""Safe audit-event recording for integrations and automation."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import AutomationAuditEvent

_MAX_METADATA_KEYS = 24
_MAX_STRING_CHARS = 200


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if depth > 2:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:_MAX_STRING_CHARS]
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, depth + 1) for item in list(value)[:20]]
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= _MAX_METADATA_KEYS:
                break
            if isinstance(key, str) and key and len(key) <= 64:
                result[key] = _sanitize_value(item, depth + 1)
        return result
    return None


def sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    return _sanitize_value(metadata)


def record_audit(
    db: Session,
    *,
    company_id: int,
    resource_type: str,
    resource_id: str,
    action: str,
    user_id: Optional[int] = None,
    status: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> AutomationAuditEvent:
    clean = sanitize_metadata(metadata)
    event = AutomationAuditEvent(
        company_id=int(company_id),
        user_id=user_id,
        resource_type=str(resource_type)[:32],
        resource_id=str(resource_id)[:128],
        action=str(action)[:64],
        status=str(status)[:32] if status is not None else None,
        metadata_json=json.dumps(clean, separators=(",", ":"), sort_keys=True),
    )
    db.add(event)
    return event
