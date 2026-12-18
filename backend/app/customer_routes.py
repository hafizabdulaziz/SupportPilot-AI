"""Customer-facing APIs: auth, company directory, discovery, support.

All customer routes use a customer-only authentication dependency. Company
scope always comes from the backend relationship rows, never from the browser.
"""

import logging
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth_routes import _require_csrf, get_bearer_token
from app.config import settings
from app.customers import accounts, relationships, sessions, support
from app.customers.catalogue import (
    company_packages,
    company_public_policies,
    company_services,
    demo_companies,
    get_demo_company,
)
from app.database import get_db
from app.discovery.assistant import answer_discovery
from app.limiter import limiter
from app.llm.errors import (
    LLMConfigurationError,
    LLMError,
    LLMModelNotFoundError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.models import Company, CustomerAccount, CustomerCompanyRelationship
from app.schemas import (
    CompanyDetailOut,
    CompanyDirectoryOut,
    CompanyPackageOut,
    CompanyPolicyOut,
    CompanyServiceOut,
    CompanySummaryOut,
    CustomerAuthResponse,
    CustomerCodeVerifyRequest,
    CustomerCodeVerifyResponse,
    CustomerDiscoveryRequest,
    CustomerDiscoveryResponse,
    CustomerLoginRequest,
    CustomerMeOut,
    CustomerMessageResponse,
    CustomerPurchaseOut,
    CustomerRegisterRequest,
    CustomerRegisterResponse,
    CustomerRelationshipDetailOut,
    CustomerRelationshipOut,
    CustomerResendCodeRequest,
    CustomerSupportHistoryOut,
    CustomerSupportRequest,
    CustomerSupportResponse,
    CustomerVerifyEmailRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/customer", tags=["Customer"])


# ---------------------------------------------------------------------------
# Cookie and dependency helpers
# ---------------------------------------------------------------------------


def _cookie_name() -> str:
    if settings.is_production():
        return f"__Host-{settings.customer_refresh_cookie_name}"
    return settings.customer_refresh_cookie_name


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_same_site,
        "path": "/",
    }


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=_cookie_name(),
        value=raw_token,
        max_age=settings.jwt_refresh_token_expiry,
        **_cookie_kwargs(),
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.set_cookie(
        key=_cookie_name(), value="", max_age=0, expires=0, **_cookie_kwargs()
    )


def get_customer_context(
    token: str = Depends(get_bearer_token),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return sessions.authenticate_access_token(db, token)
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _account(context: dict) -> CustomerAccount:
    return context["account"]


def _raise_account_error(exc: accounts.CustomerAccountError):
    raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _raise_relationship_error(exc: relationships.CustomerRelationshipError):
    raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _llm_http_error(exc: LLMError) -> HTTPException:
    if isinstance(exc, LLMTimeoutError):
        return HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The AI provider timed out. Please try again.",
        )
    if isinstance(
        exc, (LLMUnavailableError, LLMModelNotFoundError, LLMConfigurationError)
    ):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI provider is temporarily unavailable.",
        )
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="The AI provider could not answer. Please try again.",
    )


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


@router.post(
    "/auth/register",
    response_model=CustomerRegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def register_customer(
    request: Request,
    payload: CustomerRegisterRequest,
    db: Session = Depends(get_db),
):
    try:
        account = accounts.register_customer(
            db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
        )
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    return CustomerRegisterResponse(
        message=(
            "Account created pending verification. Enter the code sent to your email."
        ),
        email=account.email,
        verification_required=True,
    )


@router.post("/auth/verify-email", response_model=CustomerAuthResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def verify_customer_email(
    request: Request,
    response: Response,
    payload: CustomerVerifyEmailRequest,
    db: Session = Depends(get_db),
):
    try:
        account = accounts.verify_customer_email(
            db, email=payload.email, code=payload.code
        )
        tokens = sessions.create_session(db, account)
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    _set_refresh_cookie(response, tokens.refresh_token)
    return CustomerAuthResponse(access_token=tokens.access_token)


@router.post("/auth/resend-code", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def resend_customer_code(
    request: Request,
    payload: CustomerResendCodeRequest,
    db: Session = Depends(get_db),
):
    try:
        accounts.resend_verification(db, payload.email)
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    # Same response for unknown/already-verified emails (no enumeration).
    return CustomerMessageResponse(
        message="If an unverified account exists for this email, a new code has been sent."
    )


@router.post("/auth/login", response_model=CustomerAuthResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def login_customer(
    request: Request,
    response: Response,
    payload: CustomerLoginRequest,
    db: Session = Depends(get_db),
):
    try:
        account = accounts.login_customer(
            db, email=payload.email, password=payload.password
        )
        tokens = sessions.create_session(db, account)
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    _set_refresh_cookie(response, tokens.refresh_token)
    logger.info("customer.login.succeeded customer_id=%s", account.id)
    return CustomerAuthResponse(access_token=tokens.access_token)


@router.post("/auth/refresh", response_model=CustomerAuthResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def refresh_customer_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=True)
    raw = request.cookies.get(_cookie_name())
    if not raw:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token required.",
        )
    try:
        tokens = sessions.rotate_refresh_token(db, raw)
    except sessions.CustomerAuthError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    _set_refresh_cookie(response, tokens.refresh_token)
    return CustomerAuthResponse(access_token=tokens.access_token)


@router.post("/auth/logout", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def logout_customer(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    sessions.logout_customer(db, request.cookies.get(_cookie_name()))
    _clear_refresh_cookie(response)
    return CustomerMessageResponse(message="Signed out.")


@router.get("/auth/me", response_model=CustomerMeOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def customer_me(
    request: Request,
    context: dict = Depends(get_customer_context),
):
    account = _account(context)
    return CustomerMeOut(
        customer_id=account.id,
        email=account.email,
        full_name=account.full_name,
        email_verified=account.email_verified_at is not None,
        created_at=account.created_at,
    )


# ---------------------------------------------------------------------------
# Company directory
# ---------------------------------------------------------------------------


def _summary(company: Company) -> CompanySummaryOut:
    return CompanySummaryOut(
        id=company.id,
        name=company.name,
        slug=company.slug,
        tagline=company.tagline,
        description=company.description,
        industry=company.industry,
        founded_year=company.founded_year,
        is_demo=bool(company.is_demo),
    )


@router.get("/companies", response_model=CompanyDirectoryOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_companies(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    return CompanyDirectoryOut(
        companies=[_summary(company) for company in demo_companies(db)]
    )


@router.get("/companies/{company_id}", response_model=CompanyDetailOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def company_detail(
    request: Request,
    company_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    services = company_services(db, company.id)
    package_rows = company_packages(db, company.id)
    service_names = {service.id: service.name for service in services}
    packages = [
        CompanyPackageOut(
            id=package.id,
            code=package.code,
            name=package.name,
            description=package.description,
            price_cents=package.price_cents,
            currency=package.currency,
            service_id=package.service_id,
            service_name=service_names.get(package.service_id, ""),
        )
        for package in package_rows
    ]
    by_service: Dict[int, List[CompanyPackageOut]] = {}
    for package in packages:
        by_service.setdefault(package.service_id, []).append(package)
    return CompanyDetailOut(
        **_summary(company).model_dump(),
        packages=packages,
        services=[
            CompanyServiceOut(
                id=service.id,
                code=service.code,
                name=service.name,
                description=service.description,
                category=service.category,
                packages=by_service.get(service.id, []),
            )
            for service in services
        ],
        policies=[
            CompanyPolicyOut(
                id=policy.id,
                kind=policy.kind,
                title=policy.title,
                content=policy.content,
            )
            for policy in company_public_policies(db, company.id)
        ],
    )


# ---------------------------------------------------------------------------
# Relationships, codes and purchases
# ---------------------------------------------------------------------------


def _relationship_out(
    db, relationship: CustomerCompanyRelationship
) -> CustomerRelationshipOut:
    company = db.query(Company).filter(Company.id == relationship.company_id).first()
    return CustomerRelationshipOut(
        id=relationship.id,
        company_id=relationship.company_id,
        company_name=company.name if company else "",
        customer_code=relationship.customer_code,
        status=relationship.status,
        created_at=relationship.created_at,
    )


@router.get("/relationships", response_model=List[CustomerRelationshipOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_customer_relationships(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    return [
        _relationship_out(db, relationship)
        for relationship in relationships.list_relationships(db, _account(context))
    ]


@router.get(
    "/relationships/{company_id}", response_model=CustomerRelationshipDetailOut
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def customer_relationship_detail(
    request: Request,
    company_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    relationship = relationships.get_relationship(db, account, company_id)
    if relationship is None:
        raise HTTPException(status_code=404, detail="Relationship not found.")
    base = _relationship_out(db, relationship)
    return CustomerRelationshipDetailOut(
        **base.model_dump(),
        purchases=[
            CustomerPurchaseOut(
                id=purchase.id,
                purchase_ref=purchase.purchase_ref,
                service_name=purchase.service_name,
                amount_cents=purchase.amount_cents,
                currency=purchase.currency,
                status=purchase.status,
                details=purchase.details,
                purchased_at=purchase.purchased_at,
            )
            for purchase in relationships.relationship_purchases(db, relationship)
        ],
    )


@router.post(
    "/companies/{company_id}/verify-code", response_model=CustomerCodeVerifyResponse
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def verify_company_customer_code(
    request: Request,
    company_id: int,
    payload: CustomerCodeVerifyRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    relationship = relationships.verify_customer_code(
        db, _account(context), company.id, payload.customer_code
    )
    if relationship is None:
        # Never disclose whether a code exists for someone else.
        raise HTTPException(
            status_code=404,
            detail="Could not verify that customer code for this company.",
        )
    return CustomerCodeVerifyResponse(
        verified=True,
        company_id=company.id,
        customer_code=relationship.customer_code,
    )


@router.get(
    "/companies/{company_id}/purchases", response_model=List[CustomerPurchaseOut]
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def customer_purchases(
    request: Request,
    company_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    relationship = relationships.get_relationship(db, _account(context), company.id)
    if relationship is None:
        raise HTTPException(status_code=404, detail="Relationship not found.")
    return [
        CustomerPurchaseOut(
            id=purchase.id,
            purchase_ref=purchase.purchase_ref,
            service_name=purchase.service_name,
            amount_cents=purchase.amount_cents,
            currency=purchase.currency,
            status=purchase.status,
            details=purchase.details,
            purchased_at=purchase.purchased_at,
        )
        for purchase in relationships.relationship_purchases(db, relationship)
    ]


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


@router.post("/discovery", response_model=CustomerDiscoveryResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def discover_companies(
    request: Request,
    payload: CustomerDiscoveryRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    try:
        return answer_discovery(db, payload.message)
    except LLMError as exc:
        raise _llm_http_error(exc)


# ---------------------------------------------------------------------------
# Company-specific support
# ---------------------------------------------------------------------------


@router.post(
    "/companies/{company_id}/support", response_model=CustomerSupportResponse
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def company_support(
    request: Request,
    company_id: int,
    payload: CustomerSupportRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    try:
        relationship = relationships.get_or_create_relationship(db, account, company)
    except relationships.CustomerRelationshipError as exc:
        _raise_relationship_error(exc)

    verified = False
    if payload.customer_code:
        # Backend-only verification: code + company + authenticated owner.
        verified = (
            relationships.verify_customer_code(
                db, account, company.id, payload.customer_code
            )
            is not None
        )
    try:
        conversation, assistant_text = support.generate_support_reply(
            db,
            account=account,
            company=company,
            relationship=relationship,
            message=payload.message,
            verified=verified,
        )
    except LLMError as exc:
        db.rollback()
        raise _llm_http_error(exc)
    logger.info(
        "customer.support.replied company_id=%s customer_account_id=%s verified=%s",
        company.id,
        account.id,
        verified,
    )
    return CustomerSupportResponse(
        response=assistant_text,
        verified=verified,
        conversation_id=conversation.id,
        company_id=company.id,
        company_name=company.name,
    )


@router.get(
    "/companies/{company_id}/support/history", response_model=CustomerSupportHistoryOut
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def company_support_history(
    request: Request,
    company_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    relationship = relationships.get_relationship(db, account, company.id)
    if relationship is None:
        return CustomerSupportHistoryOut(messages=[])
    return CustomerSupportHistoryOut(
        messages=support.conversation_history(db, account, company, relationship)
    )
