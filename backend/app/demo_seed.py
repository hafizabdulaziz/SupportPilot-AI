"""Idempotent fictional demo data for the five-company customer platform.

All companies, people, emails (reserved example.com), prices and scenarios are
fictional demonstration data. The seed never overwrites a non-demo company or
an existing account, and re-running it creates no duplicates.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from app.models import (
    Company,
    CompanyPackage,
    CompanyPolicy,
    CompanyService,
    Customer,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerPurchase,
)
from app.security import hash_password

logger = logging.getLogger(__name__)

# Shared unusable password for fictional demo customer accounts: they are
# records, not sign-in accounts, and are seeded inactive.
_DEMO_PASSWORD_HASH = hash_password(secrets.token_urlsafe(48))

DEMO_COMPANIES: List[dict] = [
    {
        "name": "Webora Digital",
        "slug": "webora-digital",
        "tagline": "Websites that turn visitors into customers.",
        "industry": "Web Development and Digital Marketing",
        "founded_year": 2018,
        "description": (
            "Webora Digital is a fictional demonstration agency for web "
            "development and digital marketing, established in 2018. It builds "
            "business and e-commerce websites and helps with SEO, redesigns, "
            "maintenance and social media marketing."
        ),
        "services": [
            ("web-dev", "Business Website Development", "Marketing sites and company portals built to convert.", "Web Development"),
            ("ecommerce", "E-commerce Websites", "Online stores with catalogues, checkout and order flows.", "Web Development"),
            ("redesign", "Website Redesign", "Modernise an existing site without losing its content.", "Web Development"),
            ("maintenance", "Website Maintenance", "Updates, backups, monitoring and security fixes.", "Web Development"),
            ("seo", "SEO", "Technical and content search optimization.", "Digital Marketing"),
            ("marketing", "Digital Marketing", "Campaign planning and performance marketing.", "Digital Marketing"),
            ("social", "Social Media Marketing", "Content calendars and social campaign management.", "Digital Marketing"),
        ],
        "packages": [
            ("web-dev", "starter-website", "Starter Website", 14900, "A five-page marketing site with responsive design and basic SEO."),
            ("web-dev", "business-website", "Business Website", 29900, "A larger business site with custom design, blog and analytics setup."),
            ("ecommerce", "ecommerce-website", "E-commerce Website", 49900, "An online store with catalogue, cart, checkout and order management."),
        ],
        "policies": [
            ("policy", "Revision policy", "Every website package includes two rounds of revisions. Further changes are quoted separately."),
            ("policy", "Deposit and milestones", "Projects start with a 50% deposit; the remainder is due before launch."),
            ("faq", "How long does a website take?", "Starter sites take about two weeks, business sites three to four weeks, and e-commerce stores four to six weeks."),
        ],
        "customers": [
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
    },
    {
        "name": "Motionova Studios",
        "slug": "motionova-studios",
        "tagline": "Motion that makes your story impossible to ignore.",
        "industry": "Creative Design and Animation",
        "founded_year": 2019,
        "description": (
            "Motionova Studios is a fictional creative studio for graphic design, "
            "UI/UX, 2D and 3D animation, motion graphics and promotional video "
            "editing, established in 2019."
        ),
        "services": [
            ("graphic", "Graphic Design", "Print and digital visual design.", "Design"),
            ("uiux", "UI/UX Design", "Product interfaces and user experience flows.", "Design"),
            ("2d", "2D Animation", "Illustration-based explainer and character animation.", "Animation"),
            ("3d", "3D Animation", "Modelled and rendered product and brand animation.", "Animation"),
            ("motion", "Motion Graphics", "Animated titles, transitions and social assets.", "Animation"),
            ("editing", "Video Editing", "Cut, colour and sound for existing footage.", "Video"),
            ("promo", "Promotional Videos", "Short marketing videos from concept to final cut.", "Video"),
        ],
        "packages": [
            ("graphic", "design-starter", "Design Starter Pack", 12900, "Logo touch-ups, social templates and a simple brand sheet."),
            ("2d", "explainer-2d", "2D Explainer Video", 34900, "Up to 60 seconds of scripted 2D animation with voice-over timing."),
            ("promo", "promo-video", "Promotional Video", 24900, "A 30-second promotional edit from supplied footage."),
            ("3d", "product-3d", "3D Product Animation", 54900, "A short 3D product showcase with lighting and render."),
        ],
        "policies": [
            ("policy", "Revision policy", "Animation packages include two revision rounds; each extra round is billed per round."),
            ("faq", "Do you provide the script?", "Scriptwriting is available as an add-on; the client can also supply a script."),
        ],
        "customers": [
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
    },
    {
        "name": "Brandora Group",
        "slug": "brandora-group",
        "tagline": "Brands built to grow and teams built to scale.",
        "industry": "Branding, Business Growth and Recruitment",
        "founded_year": 2020,
        "description": (
            "Brandora Group is a fictional branding, growth and recruitment "
            "consultancy established in 2020. It designs identities, positions "
            "small businesses and supports international recruitment campaigns."
        ),
        "services": [
            ("logo", "Logo Design", "Distinctive marks with usage guidance.", "Branding"),
            ("identity", "Brand Identity", "Colour, type, voice and identity systems.", "Branding"),
            ("strategy", "Brand Strategy", "Positioning, audiences and messaging.", "Branding"),
            ("positioning", "Business Positioning", "Sharpen how a business is perceived.", "Growth"),
            ("growth", "Small-business Growth Consulting", "Practical growth planning for small teams.", "Growth"),
            ("recruitment", "International Recruitment Support", "Hiring process and candidate support.", "Recruitment"),
            ("campaign", "Recruitment Campaign Assistance", "Campaign planning and employer messaging.", "Recruitment"),
        ],
        "packages": [
            ("logo", "logo-essentials", "Logo Essentials", 17900, "A primary logo, one variation and a small usage guide."),
            ("identity", "identity-kit", "Brand Identity Kit", 44900, "Logo system, colours, typography, templates and a brand guide."),
            ("campaign", "recruitment-sprint", "Recruitment Campaign Sprint", 69900, "Positioning, job messaging and a four-week campaign plan."),
        ],
        "policies": [
            ("policy", "Revision policy", "Logo Essentials includes two concept rounds; identity projects include three."),
            ("faq", "Who owns the final logo?", "On final payment the client owns the delivered logo files and brand guide."),
        ],
        "customers": [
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
    },
    {
        "name": "Nexora Technologies",
        "slug": "nexora-technologies",
        "tagline": "Software and automation for teams that outgrow spreadsheets.",
        "industry": "Software Development and Automation",
        "founded_year": 2021,
        "description": (
            "Nexora Technologies is a fictional software and automation company "
            "established in 2021. It builds CRM and business systems, AI "
            "automation, API integrations and internal tools."
        ),
        "services": [
            ("software", "Custom Software Development", "Tailored applications and backends.", "Software"),
            ("crm", "CRM Systems", "Customer pipelines, records and reporting.", "Software"),
            ("bms", "Business Management Systems", "Operations, inventory and finance modules.", "Software"),
            ("ai", "AI Automation", "Practical automation around local or hosted models.", "Automation"),
            ("api", "API Integrations", "Connect existing systems safely.", "Automation"),
            ("workflow", "Workflow Automation", "Remove repetitive manual steps.", "Automation"),
            ("internal", "Internal Business Tools", "Small internal apps for specific teams.", "Software"),
        ],
        "packages": [
            ("crm", "crm-starter", "CRM Starter", 39900, "Contact pipeline, notes and a simple dashboard."),
            ("workflow", "automation-suite", "Business Automation Suite", 79900, "Three automated workflows with monitoring and retries."),
            ("software", "software-discovery", "Custom Software Discovery", 99900, "Requirements, architecture and a working proof of concept."),
        ],
        "policies": [
            ("policy", "Support window", "Delivered software includes 30 days of defect support; new features are quoted separately."),
            ("faq", "Do you integrate with existing tools?", "Yes, API integrations connect supported systems after a security review."),
        ],
        "customers": [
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
    },
    {
        "name": "Elevanta Consulting",
        "slug": "elevanta-consulting",
        "tagline": "Clear strategy, measurable operations.",
        "industry": "Business Consulting and Operations",
        "founded_year": 2022,
        "description": (
            "Elevanta Consulting is a fictional business consulting firm "
            "established in 2022, covering strategy, market research, process "
            "optimization, startup planning and operational consulting."
        ),
        "services": [
            ("strategy", "Business Strategy", "Goals, choices and a plan.", "Consulting"),
            ("research", "Market Research", "Competitors, demand and positioning.", "Consulting"),
            ("process", "Business Process Optimization", "Simplify and measure operations.", "Operations"),
            ("startup", "Startup Planning", "Validation, plan and first milestones.", "Consulting"),
            ("operations", "Operational Consulting", "Day-to-day operating improvements.", "Operations"),
            ("growth", "Business Growth Planning", "Prioritised growth roadmap.", "Consulting"),
        ],
        "packages": [
            ("strategy", "strategy-session", "Strategy Session", 24900, "A focused working session with a written summary."),
            ("research", "research-brief", "Market Research Brief", 49900, "A compact market and competitor brief."),
            ("operations", "operations-audit", "Operations Audit", 74900, "Process review with prioritised recommendations."),
        ],
        "policies": [
            ("policy", "Engagement terms", "Consulting engagements are scoped in writing before work starts."),
            ("faq", "How do sessions work?", "Sessions run online or on-site, with a written summary and next steps."),
        ],
        "customers": [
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
    },
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _demo_customer_id(prefix: str, email: str) -> str:
    digest = hashlib.sha256(email.encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-CUST-{digest}"


def _seed_company(db, spec: dict) -> Optional[Company]:
    company = db.query(Company).filter(Company.slug == spec["slug"]).first()
    if company is not None and not company.is_demo:
        logger.warning(
            "demo_seed.company_skipped slug=%s reason=existing_non_demo", spec["slug"]
        )
        return None
    if company is None:
        company = Company(
            name=spec["name"],
            slug=spec["slug"],
            status="active",
            tagline=spec["tagline"],
            description=spec["description"],
            industry=spec["industry"],
            founded_year=spec["founded_year"],
            is_demo=True,
        )
        db.add(company)
        db.flush()
    else:
        company.tagline = spec["tagline"]
        company.description = spec["description"]
        company.industry = spec["industry"]
        company.founded_year = spec["founded_year"]
        company.is_demo = True
    return company


def _seed_services(db, company: Company, spec: dict) -> Dict[str, CompanyService]:
    services: Dict[str, CompanyService] = {}
    for code, name, description, category in spec["services"]:
        row = (
            db.query(CompanyService)
            .filter(CompanyService.company_id == company.id, CompanyService.code == code)
            .first()
        )
        if row is None:
            row = CompanyService(
                company_id=company.id,
                code=code,
                name=name,
                description=description,
                category=category,
            )
            db.add(row)
            db.flush()
        services[code] = row
    return services


def _seed_packages(
    db, company: Company, spec: dict, services: Dict[str, CompanyService]
) -> Dict[str, CompanyPackage]:
    packages: Dict[str, CompanyPackage] = {}
    for service_code, code, name, price_cents, description in spec["packages"]:
        row = (
            db.query(CompanyPackage)
            .filter(CompanyPackage.company_id == company.id, CompanyPackage.code == code)
            .first()
        )
        if row is None:
            row = CompanyPackage(
                company_id=company.id,
                service_id=services[service_code].id,
                code=code,
                name=name,
                description=description,
                price_cents=price_cents,
                currency="USD",
                is_active=True,
                is_demo=True,
            )
            db.add(row)
            db.flush()
        packages[code] = row
    return packages


def _seed_policies(db, company: Company, spec: dict) -> None:
    for kind, title, content in spec["policies"]:
        exists = (
            db.query(CompanyPolicy)
            .filter(
                CompanyPolicy.company_id == company.id,
                CompanyPolicy.kind == kind,
                CompanyPolicy.title == title,
            )
            .first()
        )
        if exists is None:
            db.add(
                CompanyPolicy(
                    company_id=company.id,
                    kind=kind,
                    title=title,
                    content=content,
                    is_public=True,
                )
            )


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
    """Creates missing demo rows only; returns a small created/skipped summary."""
    summary = {"companies": 0, "customers": 0, "skipped": 0}
    for spec in DEMO_COMPANIES:
        company = _seed_company(db, spec)
        if company is None:
            summary["skipped"] += 1
            continue
        summary["companies"] += 1
        services = _seed_services(db, company, spec)
        packages = _seed_packages(db, company, spec, services)
        _seed_policies(db, company, spec)
        for customer_spec in spec["customers"]:
            _seed_customer(db, company, customer_spec, packages)
            summary["customers"] += 1
    db.commit()
    return summary
