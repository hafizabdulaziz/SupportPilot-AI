"""Authenticated AI provider status.

Only safe provider metadata is returned: never the Ollama URL, credentials or
server configuration. The browser cannot call the provider directly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.auth_routes import get_auth_context
from app.config import settings
from app.limiter import limiter
from app.llm.service import llm_service

router = APIRouter(prefix="/api/ai", tags=["AI"])


@router.get("/status")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def ai_status(request: Request, context: dict = Depends(get_auth_context)):
    """Reports whether a local chat model is reachable and which one is used."""
    return llm_service.status().as_public_dict()
