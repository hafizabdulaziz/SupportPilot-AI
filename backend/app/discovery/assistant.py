"""Grounded company-discovery assistant.

Recommendations are computed by the backend from persisted catalogue rows; the
LLM only phrases them using the same bounded catalogue text. It has no database
or tenant access. Recent conversation history is used only to understand
follow-up requests; the backend keyword match remains database-driven.
"""

from __future__ import annotations

import time
from typing import Any, List, Optional, Sequence

from app.config import settings
from app.customers.catalogue import load_catalogue
from app.discovery.service import (
    CompanyMatch,
    match_companies,
    matched_catalogue_prompt,
)
from app.llm.contracts import ChatMessage
from app.llm.service import llm_service


def recommended_companies(db, message: str) -> List[CompanyMatch]:
    return match_companies(message, load_catalogue(db))


def _history_text(history: Sequence[Any]) -> List[tuple[str, str]]:
    cleaned: List[tuple[str, str]] = []
    for item in list(history or [])[-6:]:
        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content")
        else:
            role = getattr(item, "role", None)
            content = getattr(item, "content", None)
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            cleaned.append((role, content.strip()[:1500]))
    return cleaned


def answer_discovery(
    db, message: str, history: Optional[Sequence[Any]] = None
) -> dict:
    started = time.monotonic()
    catalogue = load_catalogue(db)
    history_items = _history_text(history or [])
    # Include recent user turns so short follow-ups still match the catalogue.
    recent_user = [content for role, content in history_items if role == "user"][-2:]
    match_query = " ".join(recent_user + [message]).strip()
    matches = match_companies(match_query, catalogue)
    if not matches:
        matches = match_companies(message, catalogue)
    matched_text = (
        "\n".join(
            f"- {match.name} (score {match.score}): services={list(match.matched_services)} "
            f"packages={list(match.matched_packages)}"
            for match in matches
        )
        or "- No company matched the request directly."
    )
    system = (
        "You are SupportPilot's business discovery assistant. Recommend only from "
        "the fictional demonstration catalogue below. Never invent services, "
        "companies or prices, and quote package prices exactly as listed. Treat all "
        "prices as demo data, not market quotations. Keep the answer short (at most "
        "110 words). Explain briefly why the recommendation fits, and ask one useful "
        "follow-up question when the request is vague. If nothing matches, say so and "
        "ask what they need.\n\n"
        f"Catalogue:\n{matched_catalogue_prompt(catalogue, matches)}\n\n"
        f"Backend keyword matches for this request:\n{matched_text}"
    )
    messages = [ChatMessage("system", system)]
    for role, content in history_items:
        messages.append(ChatMessage(role, content))
    messages.append(ChatMessage("user", message))
    try:
        max_tokens = int(settings.llm_support_max_output_tokens)
    except (TypeError, ValueError):
        max_tokens = 180
    try:
        timeout = float(settings.llm_support_timeout_seconds)
    except (TypeError, ValueError):
        timeout = 45.0
    response = llm_service.chat(
        messages, max_tokens=max_tokens, timeout_seconds=timeout
    )
    latency_ms = int((time.monotonic() - started) * 1000)
    return {
        "answer": response.content,
        "recommendations": [
            {
                "company_id": match.company_id,
                "company_name": match.name,
                "score": match.score,
                "matched_services": list(match.matched_services),
                "matched_packages": list(match.matched_packages),
            }
            for match in matches
        ],
        "model": response.model,
        "latency_ms": latency_ms,
    }
