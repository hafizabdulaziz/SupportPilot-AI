"""Tenant-safe loaders for the public company catalogue.

Only explicitly demo/discoverable companies and their public profile,
services, packages and policies are exposed to customers. Internal company
workspace data is never selected here.
"""

from __future__ import annotations

from typing import List, Optional

from app.discovery.service import CatalogueCompany, CataloguePackage
from app.models import (
    Company,
    CompanyPackage,
    CompanyPolicy,
    CompanyService,
)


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
        .order_by(CompanyService.name.asc())
        .all()
    )


def company_packages(db, company_id: int) -> List[CompanyPackage]:
    return (
        db.query(CompanyPackage)
        .filter(CompanyPackage.company_id == company_id, CompanyPackage.is_active.is_(True))
        .order_by(CompanyPackage.price_cents.asc(), CompanyPackage.name.asc())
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


def catalogue_company(db, company: Company) -> CatalogueCompany:
    services = company_services(db, company.id)
    packages = company_packages(db, company.id)
    service_names = {service.id: service.name for service in services}
    return CatalogueCompany(
        company_id=company.id,
        name=company.name,
        slug=company.slug,
        industry=company.industry or "",
        description=company.description or "",
        services=tuple(service.name for service in services),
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


def public_company_context(db, company: Company) -> str:
    """Bounded factual context: profile, services, demo prices and policies."""
    lines = [f"Company: {company.name}"]
    if company.tagline:
        lines.append(f"Tagline: {company.tagline}")
    if company.industry:
        lines.append(f"Industry: {company.industry}")
    if company.founded_year:
        lines.append(f"Established: {company.founded_year}")
    if company.description:
        lines.append(f"About: {company.description[:800]}")
    services = company_services(db, company.id)
    if services:
        lines.append("Services:")
        for service in services:
            detail = f" - {service.description[:200]}" if service.description else ""
            lines.append(f"- {service.name}{detail}")
    packages = company_packages(db, company.id)
    if packages:
        lines.append("Demo packages and prices:")
        for package in packages:
            lines.append(
                f"- {package.name}: {package.currency} {package.price_cents / 100:.2f}"
                + (f" - {package.description[:200]}" if package.description else "")
            )
    policies = company_public_policies(db, company.id)
    if policies:
        lines.append("Policies and FAQs:")
        for policy in policies:
            lines.append(f"- [{policy.kind}] {policy.title}: {policy.content[:400]}")
    lines.append(
        "All company details and prices above are fictional demonstration data, "
        "not verified market quotations."
    )
    return "\n".join(lines)[:9000]
