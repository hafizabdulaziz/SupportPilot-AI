"""Tenant-safe loaders for the public company catalogue and company knowledge.

Only explicitly published companies and their public profile, services,
packages, policies, testimonials and FAQs are exposed to customers. Internal
company workspace data and knowledge-base documents are never selected here.
"""

from __future__ import annotations

import json
import re
from typing import Iterable, List, Optional, Sequence, Tuple

from app.discovery.service import CatalogueCompany, CataloguePackage, format_price
from app.models import (
    Company,
    CompanyPackage,
    CompanyPolicy,
    CompanyService,
    CompanyTestimonial,
)


def json_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _package_price_label(package: CompanyPackage) -> str:
    """Returns the catalogue price label, rejecting inconsistent pricing data."""
    if package.is_quote_based:
        if package.price_cents is not None:
            raise ValueError("Quote-based package must not define a numeric price.")
        return "custom quotation"
    if package.price_cents is None or int(package.price_cents) <= 0:
        raise ValueError("Fixed-price package must define a positive price.")
    return format_price(package.price_cents, package.currency)


def _verified_contact(company: Company) -> dict:
    """Returns only contact channels whose explicit status is verified."""
    website = (
        (company.website or "").strip()
        if getattr(company, "website_status", None) == "verified"
        else ""
    )
    email = (
        (company.support_email or "").strip()
        if getattr(company, "email_status", None) == "verified"
        else ""
    )
    phone = (
        (company.support_phone or "").strip()
        if getattr(company, "phone_status", None) == "verified"
        else ""
    )
    location = (
        (company.location or "").strip()
        if getattr(company, "location_status", None) in ("verified", "city_only")
        else ""
    )
    return {
        "website": website or None,
        "email": email or None,
        "phone": phone or None,
        "location": location or None,
    }


def demo_companies(db) -> List[Company]:
    return (
        db.query(Company)
        .filter(Company.status == "active", Company.is_demo.is_(True))
        .order_by(Company.name.asc())
        .all()
    )


def get_demo_company(db, company_id: int) -> Optional[Company]:
    return (
        db.query(Company)
        .filter(
            Company.id == company_id,
            Company.status == "active",
            Company.is_demo.is_(True),
        )
        .first()
    )


def company_services(db, company_id: int) -> List[CompanyService]:
    return (
        db.query(CompanyService)
        .filter(CompanyService.company_id == company_id, CompanyService.is_active.is_(True))
        .order_by(CompanyService.sort_order.asc(), CompanyService.name.asc())
        .all()
    )


def company_packages(db, company_id: int) -> List[CompanyPackage]:
    return (
        db.query(CompanyPackage)
        .filter(CompanyPackage.company_id == company_id, CompanyPackage.is_active.is_(True))
        .order_by(CompanyPackage.sort_order.asc(), CompanyPackage.price_cents.asc(), CompanyPackage.name.asc())
        .all()
    )


def company_public_policies(db, company_id: int) -> List[CompanyPolicy]:
    return (
        db.query(CompanyPolicy)
        .filter(
            CompanyPolicy.company_id == company_id,
            CompanyPolicy.is_public.is_(True),
        )
        .order_by(CompanyPolicy.kind.asc(), CompanyPolicy.title.asc())
        .all()
    )


def company_testimonials(db, company_id: int) -> List[CompanyTestimonial]:
    return (
        db.query(CompanyTestimonial)
        .filter(
            CompanyTestimonial.company_id == company_id,
            CompanyTestimonial.is_public.is_(True),
        )
        .order_by(CompanyTestimonial.id.asc())
        .all()
    )


def catalogue_company(db, company: Company) -> CatalogueCompany:
    services = company_services(db, company.id)
    packages = company_packages(db, company.id)
    service_names = {service.id: service.name for service in services}
    extra = " ".join(
        filter(
            None,
            [
                company.about or "",
                company.tagline or "",
                " ".join(
                    f"{service.category or ''} {service.description or ''}"
                    for service in services
                ),
            ],
        )
    )
    return CatalogueCompany(
        company_id=company.id,
        name=company.name,
        slug=company.slug,
        industry=company.industry or "",
        description=f"{company.description or ''} {extra}".strip(),
        services=tuple(
            f"{service.name} {service.category or ''}".strip() for service in services
        ),
        packages=tuple(
            CataloguePackage(
                name=package.name,
                price_cents=package.price_cents,
                currency=package.currency,
                service_name=service_names.get(package.service_id, ""),
                is_quote_based=bool(package.is_quote_based),
            )
            for package in packages
        ),
        owner_name=company.owner_name or "",
        owner_role=company.owner_role or "",
        owner_bio=company.owner_bio or "",
    )


def load_catalogue(db) -> List[CatalogueCompany]:
    return [catalogue_company(db, company) for company in demo_companies(db)]


def service_context_lines(db, company: Company) -> List[str]:
    services = company_services(db, company.id)
    packages = company_packages(db, company.id)
    by_service: dict[int, List[CompanyPackage]] = {}
    for package in packages:
        by_service.setdefault(package.service_id, []).append(package)
    lines: List[str] = []
    for service in services:
        lines.append(
            f"Service: {service.name} [{service.category or 'General'}]"
            + (f" - {service.description}" if service.description else "")
        )
        if service.full_description:
            lines.append(f"  Details: {service.full_description}")
        features = json_list(service.features)
        if features:
            lines.append(f"  Features: {', '.join(features)}")
        deliverables = json_list(service.deliverables)
        if deliverables:
            lines.append(f"  Deliverables: {', '.join(deliverables)}")
        if service.duration:
            lines.append(f"  Typical timeline: {service.duration}")
        requirements = json_list(service.requirements)
        if requirements:
            lines.append(f"  Client requirements: {', '.join(requirements)}")
        if service.terms:
            lines.append(f"  Terms: {service.terms}")
        if service.price_note:
            lines.append(f"  Pricing note: {service.price_note}")
        for package in by_service.get(service.id, []):
            price = _package_price_label(package)
            lines.append(
                f"  Package: {package.name} - {price}"
                + (f" - {package.description}" if package.description else "")
            )
            pkg_features = json_list(package.features)
            if pkg_features:
                lines.append(f"    Includes: {', '.join(pkg_features)}")
            pkg_deliverables = json_list(package.deliverables)
            if pkg_deliverables:
                lines.append(f"    Deliverables: {', '.join(pkg_deliverables)}")
            if package.duration:
                lines.append(f"    Duration: {package.duration}")
            if package.revisions:
                lines.append(f"    Revisions: {package.revisions}")
            if package.terms:
                lines.append(f"    Terms: {package.terms}")
            if package.pricing_note:
                lines.append(f"    Pricing note: {package.pricing_note}")
    return lines


def public_company_context(db, company: Company) -> str:
    """Bounded factual context: profile, services, catalogue prices and policies."""
    lines = [f"Company: {company.name}"]
    if company.tagline:
        lines.append(f"Tagline: {company.tagline}")
    if company.industry:
        lines.append(f"Industry: {company.industry}")
    if company.founded_year:
        lines.append(f"Established: {company.founded_year}")
    contact = _verified_contact(company)
    if contact["location"]:
        lines.append(f"Location: {contact['location']}")
    if company.owner_name:
        owner_line = f"Owner/founder: {company.owner_name}"
        if company.owner_role:
            owner_line += f" ({company.owner_role})"
        lines.append(owner_line)
        if company.owner_bio:
            lines.append(f"Owner profile: {company.owner_bio}")
    else:
        lines.append("Owner/founder: not recorded in the public catalogue.")
    if company.description:
        lines.append(f"About: {company.description[:1200]}")
    if company.mission:
        lines.append(f"Mission: {company.mission}")
    if company.vision:
        lines.append(f"Vision: {company.vision}")
    if contact["website"]:
        lines.append(f"Website: {contact['website']}")
    if contact["email"]:
        lines.append(f"Support email: {contact['email']}")
    if contact["phone"]:
        lines.append(f"Phone: {contact['phone']}")
    lines.extend(service_context_lines(db, company))
    policies = company_public_policies(db, company.id)
    if policies:
        lines.append("Policies and FAQs:")
        for policy in policies:
            lines.append(f"- [{policy.kind}] {policy.title}: {policy.content[:600]}")
    testimonials = company_testimonials(db, company.id)
    if testimonials:
        lines.append("Customer testimonials:")
        for item in testimonials:
            lines.append(
                f"- {item.author_name} ({item.author_role or 'customer'}): {item.content[:300]}"
            )
    lines.append(
        "Payment is arranged manually/offline with the company; this portal takes "
        "no online payments."
    )
    return "\n".join(lines)[:14000]


def _clip_at_line(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - 3)]
    newline = cut.rfind("\n")
    if newline > limit // 2:
        cut = cut[:newline]
    return cut.rstrip() + "\n..."


def _compact_profile_text(text: str, limit: int) -> str:
    """Keeps the profile header, first description lines that fit and the
    contact footer inside a small budget so the remaining context budget is
    available for the catalogue chunks relevant to the question."""
    if len(text) <= limit:
        return text
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    header = lines[:3]
    footer_prefixes = ("Founded:", "Location:", "Support:", "Website:", "Contact:", "Owner/founder:", "Owner profile:")
    footer = [line for line in lines[3:] if line.startswith(footer_prefixes)]
    middle = [line for line in lines[3:] if line not in footer]
    selected = list(header)
    used = sum(len(line) + 1 for line in selected)
    footer_used = sum(len(line) + 1 for line in footer)
    body_budget = max(0, limit - footer_used)
    added_middle = False
    for line in middle:
        if used + len(line) + 1 <= body_budget:
            selected.append(line)
            used += len(line) + 1
            added_middle = True
        else:
            break
    if not added_middle and middle:
        available = max(0, body_budget - used - 3)
        if available > 20:
            selected.append(middle[0][:available].rstrip() + "...")
    selected.extend(footer)
    result = "\n".join(selected)
    if len(result) > limit:
        result = _clip_at_line(result, limit)
    return result


_PRICING_HINTS = ("price", "pricing", "cost", "package", "packages", "plan", "plans", "quote", "how much", "budget")
_POLICY_HINTS = (
    "policy", "policies", "refund", "revision", "revisions", "payment", "pay",
    "paid", "delivery", "deliver", "delivered", "cancel", "cancellation",
    "ownership", "warranty", "support", "duration", "timeline", "how long",
    "deadline", "schedule", "scheduling", "confidential", "license", "licence",
)
_DELIVERABLE_HINTS = ("deliverable", "deliverables", "include", "includes", "features", "what do i get")
_REVIEW_HINTS = ("review", "testimonial", "testimonials", "client", "clients", "rating")


def relevant_company_context(
    db, company: Company, query: str, *, max_chars: int = 1600
) -> str:
    """Company-scoped context selected for the customer's question.

    Keeps the profile plus the most relevant service, package, policy and FAQ
    chunks within a bounded character budget instead of blindly truncating the
    full catalogue (which used to cut off packages and policies). Only rows
    owned by ``company.id`` are considered.
    """
    chunks = company_knowledge_chunks(db, company)
    if not chunks:
        return ""
    profile_label, profile_text = chunks[0]
    tokens = _query_tokens(query)
    query_lower = (query or "").lower()
    scored = []
    for index, (label, text) in enumerate(chunks[1:], start=1):
        haystack = f"{label}\n{text}".lower()
        label_lower = label.lower()
        score = 0
        for token in tokens:
            variants = {token}
            if token.endswith("ies") and len(token) > 4:
                variants.add(token[:-3] + "y")
            elif token.endswith("es") and len(token) > 4:
                variants.add(token[:-2])
            elif token.endswith("s") and len(token) > 3:
                variants.add(token[:-1])
            matched = any(variant in haystack for variant in variants)
            if not matched:
                continue
            if any(variant in label_lower for variant in variants):
                score += 4
            else:
                score += min(haystack.count(token), 2)
        if any(hint in query_lower for hint in _PRICING_HINTS) and label_lower.startswith(
            ("service", "package")
        ):
            score += 2
        if any(hint in query_lower for hint in _POLICY_HINTS) and not label_lower.startswith(
            ("service", "package")
        ):
            score += 2
        if any(hint in query_lower for hint in _DELIVERABLE_HINTS) and label_lower.startswith(
            ("service", "package")
        ):
            score += 2
        if any(hint in query_lower for hint in _REVIEW_HINTS) and label_lower.startswith(
            "testimonial"
        ):
            score += 4
        scored.append((score, index, label, text))

    if tokens:
        ordered = sorted(scored, key=lambda item: (-item[0], item[1]))
        # Put matching chunks first, then top up with remaining chunks in
        # catalogue order so the model still sees policies and related scope.
        matches = [item for item in ordered if item[0] > 0]
        rest = [item for item in scored if item[0] <= 0]
        selection = matches + rest
    else:
        selection = list(scored)

    parts: List[str] = []
    profile_block = f"[{profile_label}]\n{profile_text}"
    # Keep the profile useful but leave at least half of the small prompt
    # budget for the question-specific catalogue chunks. On local CPU the
    # prompt-processing time dominates latency, so this bound matters.
    profile_limit = max(240, min(600, max_chars - max_chars // 2))
    if len(profile_block) > profile_limit:
        profile_block = (
            f"[{profile_label}]\n"
            + _compact_profile_text(profile_text, max(120, profile_limit - len(profile_label) - 3))
        )
    parts.append(profile_block)
    used = len(profile_block)
    for _score, _index, label, text in selection:
        remaining = max_chars - used - 2
        if remaining < 80:
            break
        block = f"[{label}]\n{text}"
        if len(block) > remaining:
            block = _clip_at_line(block, remaining)
        if len(block) < 20:
            continue
        parts.append(block)
        used += len(block) + 2
    return "\n\n".join(parts)


_MAX_OVERVIEW_CHARS = 7200


def _overview_text(
    company: Company,
    services: Sequence[CompanyService],
    packages: Sequence[CompanyPackage],
    policies: Sequence[CompanyPolicy],
    *,
    include_descriptions: bool,
    policy_limit: int,
) -> str:
    by_service: dict[int, List[CompanyPackage]] = {}
    for package in packages:
        by_service.setdefault(package.service_id, []).append(package)

    lines: List[str] = [f"**{company.name} - public catalogue overview**"]
    contact = _verified_contact(company)
    profile_bits = [
        company.tagline or "",
        f"Industry: {company.industry}" if company.industry else "",
        f"Location: {contact['location']}" if contact["location"] else "",
        f"Support: {contact['email']}" if contact["email"] else "",
    ]
    profile = " | ".join(bit for bit in profile_bits if bit)
    if profile:
        lines.append(profile)
    if company.description:
        lines.append(f"About: {company.description.strip()[:280]}")
    if company.owner_name:
        owner_line = f"Owner: {company.owner_name}"
        if company.owner_role:
            owner_line += f" ({company.owner_role})"
        lines.append(owner_line)
    else:
        lines.append("Owner: not recorded in the public catalogue.")
    lines.append("")

    lines.append(
        f"**Services and packages ({len(services)} services, {len(packages)} packages)**"
    )
    if not services:
        lines.append("- No active services are listed in the public catalogue.")
    for service in services:
        category = f" ({service.category})" if service.category else ""
        timeline = service.duration or "timeline not specified"
        lines.append(f"- **{service.name}**{category} - timeline: {timeline}")
        if include_descriptions and service.description:
            description = " ".join(service.description.split())
            lines.append(f"  {description[:200]}")
        service_packages = by_service.get(service.id, [])
        if not service_packages:
            lines.append("  - No packages listed; contact the company for a quote.")
        for package in service_packages:
            price = _package_price_label(package)
            package_line = f"  - {package.name}: {price}"
            if package.duration:
                package_line += f" ({package.duration})"
            lines.append(package_line)

    lines.append("")
    lines.append(f"**Policies and FAQs ({len(policies)})**")
    if not policies:
        lines.append("- No public policies or FAQs are listed.")
    for policy in policies:
        content = " ".join((policy.content or "").split())
        if len(content) > policy_limit:
            content = content[: max(0, policy_limit - 3)].rstrip() + "..."
        lines.append(f"- **{policy.title}** ({policy.kind}): {content}")

    lines.extend(
        [
            "",
            "Prices are listed from the company's published catalogue and are subject to "
            "a written quotation or order confirmation. "
            "Payment is arranged manually/offline with the company; this portal takes no online payments.",
        ]
    )
    return "\n".join(lines)


def catalogue_overview_text(db, company: Company) -> str:
    """Deterministic, complete overview of the company's public catalogue.

    Broad questions ("list all services, packages, prices, policies and
    timelines") are answered directly from persisted rows instead of asking a
    small local model to summarise a truncated retrieval context. The response
    is still bounded; if a future catalogue is unusually large it is compacted
    and then clipped with an explicit note rather than silently losing rows.
    """
    services = company_services(db, company.id)
    packages = company_packages(db, company.id)
    policies = company_public_policies(db, company.id)
    full = _overview_text(
        company,
        services,
        packages,
        policies,
        include_descriptions=True,
        policy_limit=240,
    )
    if len(full) <= _MAX_OVERVIEW_CHARS:
        return full
    compact = _overview_text(
        company,
        services,
        packages,
        policies,
        include_descriptions=False,
        policy_limit=140,
    )
    if len(compact) <= _MAX_OVERVIEW_CHARS:
        return compact
    cut = compact[: _MAX_OVERVIEW_CHARS - 90].rsplit("\n", 1)[0].rstrip()
    return (
        cut
        + "\n... (Overview shortened to fit the response bound; ask about a specific service or policy for details.)"
    )


def _query_tokens(query: str) -> List[str]:
    words = re.split(r"[^a-z0-9]+", (query or "").lower())
    stop = {
        "the", "and", "for", "with", "you", "your", "our", "can", "could",
        "would", "need", "want", "what", "which", "how", "are", "about",
        "please", "tell", "from", "this", "that", "have", "has", "does",
    }
    seen: List[str] = []
    for word in words:
        if len(word) < 3 or word in stop or word in seen:
            continue
        seen.append(word)
    return seen


def company_knowledge_chunks(db, company: Company) -> List[Tuple[str, str]]:
    """Company-scoped knowledge chunks (label, text) built from public rows."""
    chunks: List[Tuple[str, str]] = []
    contact = _verified_contact(company)
    profile_bits = [
        f"Company: {company.name}",
        company.tagline or "",
        company.industry or "",
        company.description or "",
        company.about or "",
        f"Mission: {company.mission}" if company.mission else "",
        f"Vision: {company.vision}" if company.vision else "",
        f"Founded: {company.founded_year}" if company.founded_year else "",
        f"Location: {contact['location']}" if contact["location"] else "",
        f"Website: {contact['website']}" if contact["website"] else "",
        (
            f"Support: {contact['email'] or contact['phone']}"
            if (contact["email"] or contact["phone"])
            else ""
        ),
    ]
    chunks.append(("Company profile", "\n".join(bit for bit in profile_bits if bit)))
    if company.owner_name:
        owner_bits = [f"Company owner/founder: {company.owner_name}"]
        if company.owner_role:
            owner_bits.append(f"Role: {company.owner_role}")
        if company.owner_bio:
            owner_bits.append(f"Bio: {company.owner_bio}")
        owner_bits.append(
            "This is the company's owner/founder, not a staff member, employee or customer."
        )
        chunks.append(("Company owner", "\n".join(owner_bits)))
    else:
        chunks.append(
            (
                "Company owner",
                "No owner or founder is recorded in this company's public catalogue.",
            )
        )

    services = company_services(db, company.id)
    service_names = {s.id: s.name for s in services}
    packages_by_service: dict[int, List[CompanyPackage]] = {}
    for package in company_packages(db, company.id):
        packages_by_service.setdefault(package.service_id, []).append(package)

    for service in services:
        bits = [f"Service: {service.name}", service.description or "", service.full_description or ""]
        features = json_list(service.features)
        if features:
            bits.append("Features: " + ", ".join(features))
        deliverables = json_list(service.deliverables)
        if deliverables:
            bits.append("Deliverables: " + ", ".join(deliverables))
        if service.duration:
            bits.append("Timeline: " + service.duration)
        requirements = json_list(service.requirements)
        if requirements:
            bits.append("Requirements: " + ", ".join(requirements))
        if service.terms:
            bits.append("Terms: " + service.terms)
        if service.price_note:
            bits.append("Pricing: " + service.price_note)
        chunks.append((f"Service: {service.name}", "\n".join(b for b in bits if b)))
        for package in packages_by_service.get(service.id, []):
            price = _package_price_label(package)
            pbits = [
                f"Package: {package.name} ({service_names.get(package.service_id, '')})",
                package.description or "",
                f"Price: {price}",
                "Includes: " + ", ".join(json_list(package.features)) if json_list(package.features) else "",
                "Deliverables: " + ", ".join(json_list(package.deliverables)) if json_list(package.deliverables) else "",
                "Duration: " + package.duration if package.duration else "",
                "Revisions: " + package.revisions if package.revisions else "",
                "Terms: " + package.terms if package.terms else "",
                "Pricing note: " + package.pricing_note if package.pricing_note else "",
            ]
            chunks.append((f"Package: {package.name}", "\n".join(b for b in pbits if b)))
    for policy in company_public_policies(db, company.id):
        chunks.append(
            (
                f"{policy.kind.title()}: {policy.title}",
                f"{policy.title}\n{policy.content}",
            )
        )
    for item in company_testimonials(db, company.id):
        chunks.append(
            (
                f"Testimonial: {item.title}",
                f"Customer testimonial from {item.author_name}"
                + (f" ({item.author_role})" if item.author_role else "")
                + f": {item.content}",
            )
        )
    return chunks


def retrieve_company_knowledge(
    db, company: Company, query: str, *, top_k: int = 6
) -> List[Tuple[str, str, int]]:
    """Simple company-scoped lexical retrieval over the public catalogue.

    Retrieval is strictly limited to rows owned by ``company.id``. No internal
    knowledge-base documents or other companies are ever considered.
    """
    tokens = _query_tokens(query)
    if not tokens:
        tokens = []
    scored: List[Tuple[int, int, str, str]] = []
    for index, (label, text) in enumerate(company_knowledge_chunks(db, company)):
        haystack = f"{label}\n{text}".lower()
        score = 0
        for token in tokens:
            occurrences = haystack.count(token)
            if occurrences:
                score += 3 if token in label.lower() else min(occurrences, 3)
        looked_for_package = any(word in query.lower() for word in ("package", "price", "pricing", "cost", "plan"))
        if looked_for_package and label.startswith("Package"):
            score += 2
        if score > 0:
            scored.append((score, index, label, text))
    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen = scored[: max(1, top_k)]
    if not chosen:
        # Fall back to a compact summary of the profile and first services.
        chosen = [
            (0, index, label, text)
            for index, (label, text) in enumerate(company_knowledge_chunks(db, company)[:top_k])
        ]
    return [(label, text, score) for score, _index, label, text in chosen]


def company_requirement_questions(slug: str) -> List[dict]:
    from app.demo_catalogue import DEMO_CATALOGUE

    spec = DEMO_CATALOGUE.get(slug)
    return list(spec.get("requirement_questions", [])) if spec else []
