"""Per-company agent configuration persistence helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import CompanyAgentConfig
from app.schemas import AgentSettingsSchema

DEFAULT_AGENT_SETTINGS: Dict[str, Any] = {
    "handoff_enabled": True,
    "knowledge_enabled": True,
}


@dataclass
class CompanyAgentState:
    agent_id: str
    enabled: bool
    settings: Dict[str, Any]
    updated_at: Optional[object] = None
    updated_by_user_id: Optional[int] = None


def encode_settings(settings: AgentSettingsSchema | Dict[str, Any]) -> str:
    if isinstance(settings, AgentSettingsSchema):
        validated = settings
    else:
        # Validate through the allow-listed schema before persisting.
        validated = AgentSettingsSchema.model_validate(settings)
    # Store only non-default overrides so existing Phase 6 rows keep their
    # compact shape while missing keys safely fall back to secure defaults.
    payload = validated.model_dump(exclude_defaults=True)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def decode_settings(raw: Optional[str]) -> Dict[str, Any]:
    """Decodes stored settings fail-safe; corrupted values use safe defaults."""
    defaults = dict(DEFAULT_AGENT_SETTINGS)
    if not raw:
        return defaults
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return defaults
    if not isinstance(parsed, dict):
        return defaults
    try:
        validated = AgentSettingsSchema.model_validate(parsed)
    except Exception:
        return defaults
    return validated.model_dump()


def get_company_config_rows(db: Session, company_id: int) -> Dict[str, CompanyAgentConfig]:
    rows = (
        db.query(CompanyAgentConfig)
        .filter(CompanyAgentConfig.company_id == company_id)
        .all()
    )
    return {row.agent_id: row for row in rows}


def effective_state(
    rows: Dict[str, CompanyAgentConfig],
    agent_id: str,
    default_enabled: bool,
) -> CompanyAgentState:
    row = rows.get(agent_id)
    if row is None:
        return CompanyAgentState(
            agent_id=agent_id,
            enabled=default_enabled,
            settings=dict(DEFAULT_AGENT_SETTINGS),
        )
    return CompanyAgentState(
        agent_id=agent_id,
        enabled=bool(row.enabled),
        settings=decode_settings(row.settings),
        updated_at=row.updated_at,
        updated_by_user_id=row.updated_by_user_id,
    )


def upsert_company_config(
    db: Session,
    *,
    company_id: int,
    agent_id: str,
    enabled: bool,
    settings: AgentSettingsSchema,
    updated_by_user_id: int,
) -> CompanyAgentConfig:
    row = (
        db.query(CompanyAgentConfig)
        .filter(
            CompanyAgentConfig.company_id == company_id,
            CompanyAgentConfig.agent_id == agent_id,
        )
        .first()
    )
    encoded = encode_settings(settings)
    if row is None:
        row = CompanyAgentConfig(
            company_id=company_id,
            agent_id=agent_id,
            enabled=enabled,
            settings=encoded,
            updated_by_user_id=updated_by_user_id,
        )
        db.add(row)
    else:
        row.enabled = enabled
        row.settings = encoded
        row.updated_by_user_id = updated_by_user_id
    db.commit()
    db.refresh(row)
    return row
