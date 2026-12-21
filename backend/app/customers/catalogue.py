"""Tenant-safe loaders for the public company catalogue and company knowledge.

Only explicitly demo/discoverable companies and their public profile, services,
packages, policies, testimonials and FAQs are exposed to customers. Internal
company workspace data and knowledge-base documents are never selected here.
"""

from __future__ import annotations

import json
import re
from typing import Iterable, List, Optional, Sequence, Tuple

from app.discovery.service import CatalogueCompany, CataloguePackage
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
            )
            for package in packages
        ),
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
            price = (
                f"{package.currency} {package.price_cents / 100:.2f}"
                if not package.is_quote_based
                else "custom quotation"
            )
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
    """Bounded factual context: profile, services, demo prices and policies."""
    lines = [f"Company: {company.name}"]
    if company.tagline:
        lines.append(f"Tagline: {company.tagline}")
    if company.industry:
        lines.append(f"Industry: {company.industry}")
    if company.founded_year:
        lines.append(f"Established: {company.founded_year}")
    if company.location:
        lines.append(f"Location: {company.location}")
    if company.description:
        lines.append(f"About: {company.description[:1200]}")
    if company.mission:
        lines.append(f"Mission: {company.mission}")
    if company.vision:
        lines.append(f"Vision: {company.vision}")
    if company.support_email:
        lines.append(f"Support email: {company.support_email}")
    lines.extend(service_context_lines(db, company))
    policies = company_public_policies(db, company.id)
    if policies:
        lines.append("Policies and FAQs:")
        for policy in policies:
            lines.append(f"- [{policy.kind}] {policy.title}: {policy.content[:600]}")
    testimonials = company_testimonials(db, company.id)
    if testimonials:
        lines.append("Fictional demo testimonials:")
        for item in testimonials:
            lines.append(
                f"- {item.author_name} ({item.author_role or 'customer'}): {item.content[:300]}"
            )
    lines.append(
        "All company details and prices above are fictional demonstration data, "
        "not verified market quotations."
    )
    return "\n".join(lines)[:14000]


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
    profile_bits = [
        f"Company: {company.name}",
        company.tagline or "",
        company.industry or "",
        company.description or "",
        company.about or "",
        f"Mission: {company.mission}" if company.mission else "",
        f"Vision: {company.vision}" if company.vision else "",
        f"Founded: {company.founded_year}" if company.founded_year else "",
        f"Location: {company.location}" if company.location else "",
        f"Support: {company.support_email or ''} {company.support_phone or ''}".strip(),
    ]
    chunks.append(("Company profile", "\n".join(bit for bit in profile_bits if bit)))

    service_names = {s.id: s.name for s in company_services(db, company.id)}
    packages_by_service: dict[int, List[CompanyPackage]] = {}
    for package in company_packages(db, company.id):
        packages_by_service.setdefault(package.service_id, []).append(package)

    for service in company_services(db, company.id):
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
            price = (
                f"{package.currency} {package.price_cents / 100:.2f}"
                if not package.is_quote_based
                else "custom quotation"
            )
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
                f"Fictional demo testimonial from {item.author_name}: {item.content}",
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
