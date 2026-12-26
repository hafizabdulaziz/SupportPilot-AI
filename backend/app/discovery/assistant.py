"""Grounded company-discovery assistant.

Recommendations are computed by the backend from persisted catalogue rows; the
LLM only phrases them using the same bounded catalogue text. It has no database
or tenant access. Recent conversation history is used only to understand
follow-up requests; the backend keyword match remains database-driven.
"""

from __future__ import annotations

import logging
import time
from typing import Any, List, Optional, Sequence

from app.customers.catalogue import load_catalogue
from app.discovery.service import (
    CompanyMatch,
    format_price,
    match_companies,
    matched_catalogue_prompt,
)
from app.llm.bounds import support_llm_limits
from app.llm.contracts import ChatMessage
from app.llm.errors import LLMError
from app.llm.service import llm_service

logger = logging.getLogger(__name__)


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


def _fallback_answer(matches: Sequence[CompanyMatch], catalogue: Sequence[Any]) -> str:
    """Deterministic, grounded wording used only when the LLM is unavailable.

    Recommendations still come from persisted catalogue rows. The answer says
    plainly that AI wording is unavailable and never invents companies, prices
    or services.
    """
    if not matches:
        return (
            "The AI wording service is temporarily unavailable. I could not find a "
            "matching company in the public catalogue directly. "
            "Try describing the service you need, such as a website, logo, "
            "animation, automation or consulting."
        )
    by_id = {company.company_id: company for company in catalogue}
    lines = [
        "The AI wording service is temporarily unavailable, so here are the "
        "catalogue matches directly:"
    ]
    for match in matches[:3]:
        company = by_id.get(match.company_id)
        details: List[str] = []
        if match.matched_services:
            details.append("services: " + ", ".join(match.matched_services[:4]))
        if match.matched_packages:
            priced: List[str] = []
            packages_by_name = (
                {package.name: package for package in company.packages}
                if company is not None
                else {}
            )
            for name in match.matched_packages[:4]:
                package = packages_by_name.get(name)
                if package is not None:
                    if package.requires_quote:
                        priced.append(f"{name} (custom quotation)")
                    else:
                        priced.append(
                            f"{name} ({format_price(package.price_cents, package.currency)})"
                        )
                else:
                    priced.append(name)
            details.append("packages: " + ", ".join(priced))
        suffix = f" - {'; '.join(details)}" if details else ""
        lines.append(f"- **{match.name}**{suffix}")
    lines.append("Open a company profile for full package details.")
    return "\n".join(lines)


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
        "the published company catalogue below. Never invent services, "
        "companies, owners or prices, and quote package prices exactly as listed "
        "(format USD prices like USD 179.00, with two decimals and no currency "
        "symbol). Quote-based packages have no fixed price and must be described as "
        "requiring a custom quotation. If a company owner is not listed, say it is "
        "not recorded. A named owner is the founder/owner, never a staff member, "
        "employee or customer. Never claim an order, payment or delivery is confirmed. "
        "Keep the answer short (at most 110 words). Explain briefly why the "
        "recommendation fits, and ask one useful follow-up question when the request "
        "is vague. If nothing matches, say so and ask what they need.\n\n"
        f"Catalogue:\n{matched_catalogue_prompt(catalogue, matches)}\n\n"
        f"Backend keyword matches for this request:\n{matched_text}"
    )
    messages = [ChatMessage("system", system)]
    for role, content in history_items:
        messages.append(ChatMessage(role, content))
    messages.append(ChatMessage("user", message))
    max_tokens, timeout = support_llm_limits()
    try:
        response = llm_service.chat(
            messages, max_tokens=max_tokens, timeout_seconds=timeout
        )
        answer = response.content
        model = response.model
    except LLMError as exc:
        logger.warning(
            "discovery.llm_failed error=%s matches=%s",
            type(exc).__name__,
            len(matches),
        )
        answer = _fallback_answer(matches, catalogue)
        model = "rules"
    latency_ms = int((time.monotonic() - started) * 1000)
    return {
        "answer": answer,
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
        "model": model,
        "latency_ms": latency_ms,
    }
