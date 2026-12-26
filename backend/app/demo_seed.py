"""Idempotent catalogue seed data for the five published companies.

The seed only creates or updates rows that belong to seeded companies
(``is_demo``) and never overwrites a non-seeded company, existing accounts,
relationships, purchases or memberships. Re-running it creates no duplicates.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from app.demo_catalogue import DEMO_CATALOGUE
from app.models import (
    Company,
    CompanyPackage,
    CompanyPolicy,
    CompanyService,
    CompanyTestimonial,
    Customer,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerPurchase,
)
from app.security import hash_password

logger = logging.getLogger(__name__)

# Shared unusable password for seeded sample customer records: they are
# records, not sign-in accounts, and are seeded inactive.
_DEMO_PASSWORD_HASH = hash_password(secrets.token_urlsafe(48))

# Seeded customer sample scenarios (kept stable so existing development
# data and customer-code tests remain valid).
DEMO_CUSTOMERS: Dict[str, List[dict]] = {
    "webora-digital": [
        {
            "name": "Ali Khan",
            "email": "ali.khan@example.com",
            "code": "WEB-1042",
            "purchase": {
                "ref": "WEB-ORD-1042",
                "service": "Business Website",
                "package": "business-website",
                "amount_cents": 29900,
                "status": "in_progress",
                "days_ago": 12,
                "details": "Business website build is in progress. The customer asked about the design phase and the launch date.",
            },
        },
        {
            "name": "Sarah Ahmed",
            "email": "sarah.ahmed@example.com",
            "code": "WEB-2075",
            "purchase": {
                "ref": "WEB-ORD-2075",
                "service": "E-commerce Website",
                "package": "ecommerce-website",
                "amount_cents": 49900,
                "status": "delivered",
                "days_ago": 40,
                "details": "E-commerce store delivered. The customer reported a shipping-configuration issue for physical product delivery.",
            },
        },
    ],
    "motionova-studios": [
        {
            "name": "Hamza Malik",
            "email": "hamza.malik@example.com",
            "code": "MOT-2081",
            "purchase": {
                "ref": "MOT-ORD-2081",
                "service": "2D Animation",
                "package": "explainer-2d",
                "amount_cents": 34900,
                "status": "revision_requested",
                "days_ago": 8,
                "details": "2D explainer animation in review. The customer requested a revision of the second scene.",
            },
        },
        {
            "name": "Emma Wilson",
            "email": "emma.wilson@example.com",
            "code": "MOT-2150",
            "purchase": {
                "ref": "MOT-ORD-2150",
                "service": "Promotional Videos",
                "package": "promo-video",
                "amount_cents": 24900,
                "status": "delivered",
                "days_ago": 25,
                "details": "Promotional video delivered. The customer asked about an optional 15-second cut-down.",
            },
        },
    ],
    "brandora-group": [
        {
            "name": "Usman Tariq",
            "email": "usman.tariq@example.com",
            "code": "BRA-3104",
            "purchase": {
                "ref": "BRA-ORD-3104",
                "service": "Logo Design",
                "package": "logo-essentials",
                "amount_cents": 17900,
                "status": "revision_requested",
                "days_ago": 6,
                "details": "Logo design revision requested. The customer wants a warmer colour direction.",
            },
        },
        {
            "name": "Olivia Brown",
            "email": "olivia.brown@example.com",
            "code": "BRA-3177",
            "purchase": {
                "ref": "BRA-ORD-3177",
                "service": "International Recruitment Support",
                "package": "recruitment-sprint",
                "amount_cents": 69900,
                "status": "inquiry",
                "days_ago": 3,
                "details": "Recruitment campaign inquiry. The customer asked about timelines and candidate sourcing.",
            },
        },
    ],
    "nexora-technologies": [
        {
            "name": "Ahmed Raza",
            "email": "ahmed.raza@example.com",
            "code": "NEX-4207",
            "purchase": {
                "ref": "NEX-ORD-4207",
                "service": "CRM Systems",
                "package": "crm-starter",
                "amount_cents": 39900,
                "status": "integration_issue",
                "days_ago": 10,
                "details": "CRM integration issue. The customer reported that a webhook sync stopped updating contacts.",
            },
        },
        {
            "name": "Daniel Smith",
            "email": "daniel.smith@example.com",
            "code": "NEX-4288",
            "purchase": {
                "ref": "NEX-ORD-4288",
                "service": "AI Automation",
                "package": "automation-suite",
                "amount_cents": 79900,
                "status": "completed",
                "days_ago": 55,
                "details": "AI automation suite completed. The customer asked about extending it with another workflow.",
            },
        },
    ],
    "elevanta-consulting": [
        {
            "name": "Hassan Ali",
            "email": "hassan.ali@example.com",
            "code": "ELE-5012",
            "purchase": {
                "ref": "ELE-ORD-5012",
                "service": "Operational Consulting",
                "package": "operations-audit",
                "amount_cents": 74900,
                "status": "scheduled",
                "days_ago": 4,
                "details": "Operational consulting appointment inquiry. The customer asked what to prepare before the audit.",
            },
        },
        {
            "name": "Sophia Martin",
            "email": "sophia.martin@example.com",
            "code": "ELE-5086",
            "purchase": {
                "ref": "ELE-ORD-5086",
                "service": "Market Research",
                "package": "research-brief",
                "amount_cents": 49900,
                "status": "in_progress",
                "days_ago": 15,
                "details": "Market research brief in progress. The customer asked about the interview summary.",
            },
        },
    ],
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _demo_customer_id(prefix: str, email: str) -> str:
    digest = hashlib.sha256(email.encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-CUST-{digest}"


def _json_list(values: List[str]) -> str:
    return json.dumps(list(values), ensure_ascii=False)


def _seed_company(db, slug: str, spec: dict) -> Optional[Company]:
    company = db.query(Company).filter(Company.slug == slug).first()
    if company is not None and not company.is_demo:
        logger.warning(
            "demo_seed.company_skipped slug=%s reason=existing_non_demo", slug
        )
        return None
    if company is None:
        company = Company(
            name=spec["name"],
            slug=slug,
            status="active",
            is_demo=True,
        )
        db.add(company)
        db.flush()
    # Update public demo profile fields only on our own demo company.
    company.name = spec["name"]
    company.status = "active"
    company.tagline = spec["tagline"]
    company.description = spec["description"]
    company.about = spec["about"]
    company.mission = spec["mission"]
    company.vision = spec["vision"]
    company.industry = spec["industry"]
    company.founded_year = spec["founded_year"]
    company.location = spec["location"]
    company.location_status = spec.get("location_status", "city_only" if spec["location"] else "not_provided")
    company.website = spec["website"]
    company.website_status = spec.get(
        "website_status", "verified" if spec["website"] else "not_provided"
    )
    company.support_email = spec["support_email"]
    company.email_status = spec.get(
        "email_status", "verified" if spec["support_email"] else "not_provided"
    )
    company.support_phone = spec["support_phone"]
    company.phone_status = spec.get(
        "phone_status", "verified" if spec["support_phone"] else "not_provided"
    )
    company.owner_name = spec.get("owner_name")
    company.owner_role = spec.get("owner_role")
    company.owner_bio = spec.get("owner_bio")
    company.is_demo = True
    return company


def _seed_services(
    db, company: Company, spec: dict
) -> Dict[str, CompanyService]:
    services: Dict[str, CompanyService] = {}
    wanted_codes = {item["code"] for item in spec["services"]}
    for item in spec["services"]:
        row = (
            db.query(CompanyService)
            .filter(
                CompanyService.company_id == company.id,
                CompanyService.code == item["code"],
            )
            .first()
        )
        if row is None:
            row = CompanyService(company_id=company.id, code=item["code"])
            db.add(row)
        row.name = item["name"]
        row.description = item["description"]
        row.full_description = item["full_description"]
        row.category = item["category"]
        row.features = _json_list(item["features"])
        row.deliverables = _json_list(item["deliverables"])
        row.duration = item["duration"]
        row.requirements = _json_list(item["requirements"])
        row.terms = item["terms"]
        row.price_note = item["price_note"]
        row.is_quote_based = bool(item["is_quote_based"])
        row.sort_order = int(item["sort_order"] or 0)
        row.is_active = True
        db.flush()
        services[item["code"]] = row
    # Retire demo services that are no longer part of the published catalogue
    # without deleting history rows that packages may reference.
    stale = (
        db.query(CompanyService)
        .filter(
            CompanyService.company_id == company.id,
            CompanyService.code.notin_(wanted_codes),
        )
        .all()
    )
    for row in stale:
        row.is_active = False
    return services


def _seed_packages(
    db, company: Company, spec: dict, services: Dict[str, CompanyService]
) -> Dict[str, CompanyPackage]:
    packages: Dict[str, CompanyPackage] = {}
    wanted_codes = {item["code"] for item in spec["packages"]}
    for item in spec["packages"]:
        quote_based = bool(item["is_quote_based"])
        price_cents = item["price_cents"]
        if quote_based:
            if price_cents is not None:
                raise ValueError(
                    f"Quote-based package {item['code']!r} must not define a price."
                )
        elif (
            not isinstance(price_cents, int)
            or isinstance(price_cents, bool)
            or price_cents <= 0
        ):
            raise ValueError(
                f"Fixed-price package {item['code']!r} must define a positive price."
            )
        row = (
            db.query(CompanyPackage)
            .filter(
                CompanyPackage.company_id == company.id,
                CompanyPackage.code == item["code"],
            )
            .first()
        )
        if row is None:
            row = CompanyPackage(company_id=company.id, code=item["code"])
            db.add(row)
        row.service_id = services[item["service"]].id
        row.name = item["name"]
        row.description = item["description"]
        row.price_cents = None if quote_based else int(price_cents)
        row.currency = item["currency"]
        row.features = _json_list(item["features"])
        row.deliverables = _json_list(item["deliverables"])
        row.duration = item["duration"]
        row.revisions = item["revisions"]
        row.requirements = _json_list(item["requirements"])
        row.terms = item["terms"]
        row.pricing_note = item["pricing_note"]
        row.is_quote_based = bool(item["is_quote_based"])
        row.sort_order = int(item["sort_order"] or 0)
        row.is_active = True
        row.is_demo = True
        db.flush()
        packages[item["code"]] = row
    stale = (
        db.query(CompanyPackage)
        .filter(
            CompanyPackage.company_id == company.id,
            CompanyPackage.code.notin_(wanted_codes),
            CompanyPackage.is_demo.is_(True),
        )
        .all()
    )
    for row in stale:
        row.is_active = False
    return packages


def _seed_policies(db, company: Company, spec: dict) -> None:
    wanted = {(item["kind"], item["title"]) for item in spec["policies"]}
    for item in spec["policies"]:
        row = (
            db.query(CompanyPolicy)
            .filter(
                CompanyPolicy.company_id == company.id,
                CompanyPolicy.kind == item["kind"],
                CompanyPolicy.title == item["title"],
            )
            .first()
        )
        if row is None:
            row = CompanyPolicy(
                company_id=company.id,
                kind=item["kind"],
                title=item["title"],
            )
            db.add(row)
        row.content = item["content"]
        row.is_public = True
    # Retire legacy seeded policies (for example the old "Demo pricing notice"
    # legal notice) that are no longer part of the published catalogue.
    stale = (
        db.query(CompanyPolicy)
        .filter(CompanyPolicy.company_id == company.id)
        .all()
    )
    for row in stale:
        if (row.kind, row.title) not in wanted:
            row.is_public = False


def _seed_testimonials(db, company: Company, spec: dict) -> None:
    for item in spec.get("testimonials", []):
        row = (
            db.query(CompanyTestimonial)
            .filter(
                CompanyTestimonial.company_id == company.id,
                CompanyTestimonial.title == item["title"],
            )
            .first()
        )
        if row is None:
            row = CompanyTestimonial(
                company_id=company.id,
                title=item["title"],
            )
            db.add(row)
        row.author_name = item["author_name"]
        row.author_role = item["author_role"]
        row.content = item["content"]
        row.rating = item["rating"]
        row.is_demo = True
        row.is_public = True


def _seed_customer(
    db,
    company: Company,
    spec: dict,
    packages: Dict[str, CompanyPackage],
) -> None:
    normalized = spec["email"].strip().lower()
    account = (
        db.query(CustomerAccount)
        .filter(CustomerAccount.email == normalized)
        .first()
    )
    if account is not None and account.is_active:
        logger.warning(
            "demo_seed.customer_skipped email=%s reason=existing_active_account",
            normalized,
        )
        return
    if account is None:
        account = CustomerAccount(
            email=normalized,
            full_name=spec["name"],
            hashed_password=_DEMO_PASSWORD_HASH,
            is_active=False,
            email_verified_at=_utcnow(),
        )
        db.add(account)
        db.flush()

    prefix = spec["code"].split("-")[0]
    customer_id = _demo_customer_id(prefix, normalized)
    customer = (
        db.query(Customer).filter(Customer.customer_id == customer_id).first()
    )
    if customer is None:
        customer = Customer(
            company_id=company.id, customer_id=customer_id, name=spec["name"]
        )
        db.add(customer)
        db.flush()

    relationship = (
        db.query(CustomerCompanyRelationship)
        .filter(
            CustomerCompanyRelationship.customer_account_id == account.id,
            CustomerCompanyRelationship.company_id == company.id,
        )
        .first()
    )
    if relationship is None:
        relationship = CustomerCompanyRelationship(
            customer_account_id=account.id,
            company_id=company.id,
            company_customer_id=customer_id,
            customer_code=spec["code"],
            status="active",
        )
        db.add(relationship)
        db.flush()

    purchase = spec["purchase"]
    exists = (
        db.query(CustomerPurchase)
        .filter(
            CustomerPurchase.company_id == company.id,
            CustomerPurchase.purchase_ref == purchase["ref"],
        )
        .first()
    )
    if exists is None:
        package = packages.get(purchase.get("package") or "")
        db.add(
            CustomerPurchase(
                company_id=company.id,
                customer_id=customer_id,
                package_id=package.id if package else None,
                service_name=purchase["service"],
                purchase_ref=purchase["ref"],
                amount_cents=purchase["amount_cents"],
                currency="USD",
                status=purchase["status"],
                details=purchase["details"],
                purchased_at=_utcnow() - timedelta(days=purchase["days_ago"]),
            )
        )


def seed_demo_data(db) -> dict:
    """Creates or updates demo rows only; returns a small summary."""
    summary = {"companies": 0, "customers": 0, "skipped": 0}
    for slug, spec in DEMO_CATALOGUE.items():
        company = _seed_company(db, slug, spec)
        if company is None:
            summary["skipped"] += 1
            continue
        summary["companies"] += 1
        services = _seed_services(db, company, spec)
        packages = _seed_packages(db, company, spec, services)
        _seed_policies(db, company, spec)
        _seed_testimonials(db, company, spec)
        for customer_spec in DEMO_CUSTOMERS.get(slug, []):
            _seed_customer(db, company, customer_spec, packages)
            summary["customers"] += 1
    db.commit()
    return summary


# Backwards-compatible alias for tests/tools that imported DEMO_COMPANIES.
DEMO_COMPANIES = list(DEMO_CATALOGUE.values())
