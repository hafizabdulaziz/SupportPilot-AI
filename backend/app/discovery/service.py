"""Deterministic, database-backed company matching for discovery.

The LLM never gets database access. The backend loads the public catalogue,
ranks companies with this pure function and passes only the bounded catalogue
text to the model, so every recommendation and price is traceable to a row.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "you",
        "your",
        "our",
        "can",
        "could",
        "would",
        "need",
        "want",
        "looking",
        "please",
        "help",
        "have",
        "has",
        "that",
        "this",
        "from",
        "company",
        "service",
        "services",
        "price",
        "prices",
        "about",
        "which",
        "what",
        "who",
        "how",
        "are",
        "any",
        "some",
        "good",
        "best",
        "affordable",
    }
)


@dataclass(frozen=True)
class CataloguePackage:
    name: str
    price_cents: int
    currency: str
    service_name: str


@dataclass(frozen=True)
class CatalogueCompany:
    company_id: int
    name: str
    slug: str
    industry: str = ""
    description: str = ""
    services: Tuple[str, ...] = ()
    packages: Tuple[CataloguePackage, ...] = ()

    def searchable_profile(self) -> str:
        return " ".join(
            part for part in (self.name, self.industry, self.description, self.slug) if part
        ).lower()


@dataclass(frozen=True)
class CompanyMatch:
    company_id: int
    name: str
    score: int
    matched_services: Tuple[str, ...] = ()
    matched_packages: Tuple[str, ...] = ()


def _tokens(query: str) -> List[str]:
    words = re.split(r"[^a-z0-9]+", (query or "").lower())
    seen: List[str] = []
    for word in words:
        if len(word) < 3 or word in _STOPWORDS or word in seen:
            continue
        seen.append(word)
    return seen


def match_companies(
    query: str, catalogue: Sequence[CatalogueCompany], *, limit: int = 3
) -> List[CompanyMatch]:
    tokens = _tokens(query)
    if not tokens:
        return []
    matches: List[CompanyMatch] = []
    for company in catalogue:
        profile = company.searchable_profile()
        package_text = " ".join(
            f"{package.name} {package.service_name}".lower()
            for package in company.packages
        )
        score = 0
        matched_services: List[str] = []
        matched_packages: List[str] = []
        for token in tokens:
            service_hits = [name for name in company.services if token in name.lower()]
            if service_hits:
                score += 3
                matched_services.extend(service_hits)
                continue
            if token in package_text:
                score += 2
                matched_packages.extend(
                    package.name
                    for package in company.packages
                    if token in f"{package.name} {package.service_name}".lower()
                )
                continue
            if token in profile:
                score += 1
        if score > 0:
            matches.append(
                CompanyMatch(
                    company_id=company.company_id,
                    name=company.name,
                    score=score,
                    matched_services=tuple(dict.fromkeys(matched_services)),
                    matched_packages=tuple(dict.fromkeys(matched_packages)),
                )
            )
    matches.sort(key=lambda item: (-item.score, item.name.lower()))
    return matches[: max(1, limit)]


def format_price(price_cents: int, currency: str = "USD") -> str:
    symbol = "$" if (currency or "USD").upper() == "USD" else f"{currency} "
    return f"{symbol}{price_cents / 100:,.2f}"


def catalogue_prompt(companies: Iterable[CatalogueCompany]) -> str:
    """Bounded, factual catalogue text for the model (demo data, not quotes)."""
    lines: List[str] = []
    for company in companies:
        lines.append(
            f"Company: {company.name} (id={company.company_id})"
            + (f" - {company.industry}" if company.industry else "")
        )
        if company.description:
            lines.append(f"About: {company.description[:400]}")
        if company.services:
            lines.append("Services: " + "; ".join(company.services))
        for package in company.packages:
            lines.append(
                f"Package: {package.name} - {format_price(package.price_cents, package.currency)}"
                f" ({package.service_name})"
            )
        lines.append("")
    return "\n".join(lines)[:9000]
