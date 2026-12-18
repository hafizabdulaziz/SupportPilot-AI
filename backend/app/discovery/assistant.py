"""Grounded company-discovery assistant.

Recommendations are computed by the backend from persisted catalogue rows; the
LLM only phrases them using the same bounded catalogue text. It has no database
or tenant access.
"""

from __future__ import annotations

from typing import List

from app.customers.catalogue import load_catalogue
from app.discovery.service import CompanyMatch, catalogue_prompt, match_companies
from app.llm.contracts import ChatMessage
from app.llm.service import llm_service


def recommended_companies(db, message: str) -> List[CompanyMatch]:
    return match_companies(message, load_catalogue(db))


def answer_discovery(db, message: str) -> dict:
    catalogue = load_catalogue(db)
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
        "prices as demo data, not market quotations. Explain briefly why the "
        "recommendation fits, and ask one useful follow-up question when the request "
        "is vague. If nothing matches, say so and ask what they need.\n\n"
        f"Catalogue:\n{catalogue_prompt(catalogue)}\n"
        f"Backend keyword matches for this request:\n{matched_text}"
    )
    response = llm_service.chat(
        [ChatMessage("system", system), ChatMessage("user", message)]
    )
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
    }
