"""Deterministic, database-backed company matching for discovery.

The LLM never gets database access. The backend loads the public catalogue,
ranks companies with this pure function and passes only the bounded catalogue
text to the model, so every recommendation and price is traceable to a row.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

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
    price_cents: Optional[int]
    currency: str
    service_name: str
    is_quote_based: bool = False

    @property
    def requires_quote(self) -> bool:
        return bool(self.is_quote_based or self.price_cents is None)


@dataclass(frozen=True)
class CatalogueCompany:
    company_id: int
    name: str
    slug: str
    industry: str = ""
    description: str = ""
    services: Tuple[str, ...] = ()
    packages: Tuple[CataloguePackage, ...] = ()
    owner_name: str = ""
    owner_role: str = ""
    owner_bio: str = ""

    def searchable_profile(self) -> str:
        return " ".join(
            part
            for part in (
                self.name,
                self.industry,
                self.description,
                self.slug,
                self.owner_name,
                self.owner_role,
            )
            if part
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
        profile_hits = 0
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
                profile_hits += 1
        # Reward focused matches where one service name covers several query
        # terms (for example "business strategy" or "market research") so
        # broad catalogues do not outweigh a specialist on alphabetical ties.
        coherence_bonus = 0
        for service_name in company.services:
            lowered = service_name.lower()
            hits = sum(1 for token in tokens if token in lowered)
            if hits >= 2:
                coherence_bonus += hits
        score += min(coherence_bonus, 8)
        score += min(profile_hits, 2)
        for first, second in zip(tokens, tokens[1:]):
            phrase = f"{first} {second}"
            if phrase in profile or any(phrase in name.lower() for name in company.services):
                score += 3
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


def format_price(price_cents: Optional[int], currency: str = "USD") -> str:
    """Formats catalogue prices consistently as ``USD 1,234.00``."""
    if price_cents is None:
        return "custom quotation"
    code = (currency or "USD").strip().upper() or "USD"
    return f"{code} {price_cents / 100:,.2f}"


def package_price_label(package: CataloguePackage) -> str:
    if package.requires_quote:
        return "custom quotation"
    return format_price(package.price_cents, package.currency)


def catalogue_prompt(companies: Iterable[CatalogueCompany]) -> str:
    """Bounded, factual catalogue text for the model (published catalogue)."""
    lines: List[str] = []
    for company in companies:
        lines.append(
            f"Company: {company.name} (id={company.company_id})"
            + (f" - {company.industry}" if company.industry else "")
        )
        if company.description:
            lines.append(f"About: {company.description[:400]}")
        if company.owner_name:
            owner_line = f"Owner/founder: {company.owner_name}"
            if company.owner_role:
                owner_line += f" ({company.owner_role})"
            lines.append(owner_line)
            if company.owner_bio:
                lines.append(f"Owner bio: {company.owner_bio[:240]}")
        else:
            lines.append("Owner/founder: not recorded.")
        if company.services:
            lines.append("Services: " + "; ".join(company.services))
        for package in company.packages:
            lines.append(
                f"Package: {package.name} - {package_price_label(package)}"
                f" ({package.service_name})"
            )
        lines.append("")
    return "\n".join(lines)[:9000]


def matched_catalogue_prompt(
    companies: Sequence[CatalogueCompany],
    matches: Sequence[CompanyMatch],
    *,
    max_chars: int = 2600,
) -> str:
    """Compact catalogue prompt: full packages for the top matches and a
    short summary for the others. Keeps local CPU prompts fast while every
    fact remains traceable to persisted rows."""
    matched_by_id = {match.company_id: match for match in matches}
    detailed_ids = {match.company_id for match in matches[:2]}
    detailed: List[str] = []
    compact: List[str] = []
    for company in companies:
        header = (
            f"Company: {company.name} - {company.industry or 'General'}"
            if company.industry
            else f"Company: {company.name}"
        )
        if company.company_id in detailed_ids:
            match = matched_by_id[company.company_id]
            lines = [header]
            if company.description:
                lines.append(f"About: {company.description[:200]}")
            if company.owner_name:
                owner_line = f"Owner/founder: {company.owner_name}"
                if company.owner_role:
                    owner_line += f" ({company.owner_role})"
                lines.append(owner_line)
            if company.services:
                lines.append("Services: " + "; ".join(company.services[:8]))
            matched_package_names = set(match.matched_packages)
            ordered_packages = sorted(
                company.packages,
                key=lambda package: (
                    0 if package.name in matched_package_names else 1,
                    package.price_cents is None,
                    package.price_cents or 0,
                    package.name,
                ),
            )
            for package in ordered_packages[:5]:
                lines.append(
                    f"Package: {package.name} - {package_price_label(package)}"
                    f" ({package.service_name})"
                )
            detailed.append("\n".join(lines))
        else:
            compact.append(f"- {company.name}" + (f" ({company.industry})" if company.industry else ""))
    parts = []
    if detailed:
        parts.append("Companies matching the request:\n" + "\n\n".join(detailed))
    if compact:
        parts.append("Other companies (names only):\n" + "\n".join(compact))
    prompt = "\n\n".join(parts)
    return prompt[:max_chars]
