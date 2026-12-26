"""Customer-facing APIs: auth, company directory, discovery, support.

All customer routes use a customer-only authentication dependency. Company
scope always comes from the backend relationship rows, never from the browser.
"""

import logging
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, Security, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth_routes import _require_csrf, bearer_scheme, get_bearer_token
from app.config import settings
from app.customers import (
    accounts,
    avatar as avatar_module,
    conversations,
    orders as orders_module,
    relationships,
    sessions,
    support,
)
from app.customers.catalogue import (
    company_packages,
    company_public_policies,
    company_requirement_questions,
    company_services,
    company_testimonials,
    demo_companies,
    get_demo_company,
    json_list,
)
from app.database import SessionLocal, get_db
from app.discovery.assistant import answer_discovery
from app.limiter import limiter
from app.llm.errors import (
    LLMConfigurationError,
    LLMError,
    LLMModelNotFoundError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.models import (
    Company,
    CompanyPackage,
    CompanyService,
    CustomerAccount,
    CustomerCompanyRelationship,
)
from app.schemas import (
    CompanyDetailOut,
    CompanyDirectoryOut,
    CompanyPackageOut,
    CompanyPolicyOut,
    CompanyServiceOut,
    CompanySummaryOut,
    CompanyTestimonialOut,
    CustomerActivityEventOut,
    CustomerAuthResponse,
    CustomerCodeVerifyRequest,
    CustomerCodeVerifyResponse,
    CustomerConversationCreateRequest,
    CustomerConversationDeleteResponse,
    CustomerConversationDetailOut,
    CustomerConversationListOut,
    CustomerConversationOut,
    CustomerConversationRenameRequest,
    CustomerDiscoveryRequest,
    CustomerDiscoveryResponse,
    CustomerLoginRequest,
    CustomerMeOut,
    CustomerMessageResponse,
    CustomerOrderCancelRequest,
    CustomerOrderCreateRequest,
    CustomerOrderOut,
    CustomerOrderRequirementsRequest,
    CustomerOrderSummaryOut,
    CustomerPasswordChangeRequest,
    CustomerProfileUpdateRequest,
    CustomerPurchaseOut,
    CustomerRegisterRequest,
    CustomerRegisterResponse,
    CustomerRelationshipDetailOut,
    CustomerRelationshipOut,
    CustomerResendCodeRequest,
    CustomerSessionOut,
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
    headers = {}
    if exc.code:
        headers["X-Customer-Auth-Code"] = exc.code
    if exc.retry_after is not None:
        headers["Retry-After"] = str(int(exc.retry_after))
    raise HTTPException(
        status_code=exc.status_code,
        detail=str(exc),
        headers=headers or None,
    )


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
    _require_csrf(request, required=False)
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
        resend_cooldown_seconds=int(settings.customer_otp_resend_cooldown_seconds),
    )


@router.post("/auth/verify-email", response_model=CustomerAuthResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def verify_customer_email(
    request: Request,
    response: Response,
    payload: CustomerVerifyEmailRequest,
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    try:
        account = accounts.verify_customer_email(
            db, email=payload.email, code=payload.code
        )
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    try:
        tokens = sessions.create_session(db, account)
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.verify.failed reason=session_error error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        )
    _set_refresh_cookie(response, tokens.refresh_token)
    return CustomerAuthResponse(access_token=tokens.access_token)


@router.post("/auth/resend-code", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def resend_customer_code(
    request: Request,
    payload: CustomerResendCodeRequest,
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    try:
        accounts.resend_verification(db, payload.email)
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    # Same response for unknown/already-verified emails (no enumeration).
    return CustomerMessageResponse(
        message="If an unverified account exists for this email, a new code has been sent.",
        resend_cooldown_seconds=int(settings.customer_otp_resend_cooldown_seconds),
    )


@router.post("/auth/login", response_model=CustomerAuthResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def login_customer(
    request: Request,
    response: Response,
    payload: CustomerLoginRequest,
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    try:
        account = accounts.login_customer(
            db, email=payload.email, password=payload.password
        )
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    # A successful sign-in after the first session marks the account as
    # returning. Persisted in the same commit as the new session so a failed
    # session creation never flips the greeting state.
    if not account.returning_customer:
        account.returning_customer = True
    try:
        tokens = sessions.create_session(db, account)
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.login.failed reason=session_error error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        )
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
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.refresh.failed reason=rotation_error error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        )
    _set_refresh_cookie(response, tokens.refresh_token)
    return CustomerAuthResponse(access_token=tokens.access_token)


@router.post("/auth/logout", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def logout_customer(
    request: Request,
    response: Response,
    credentials=Security(bearer_scheme),
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    access_token: Optional[str] = None
    if (
        credentials is not None
        and credentials.scheme.lower() == "bearer"
        and credentials.credentials
    ):
        access_token = credentials.credentials
    try:
        sessions.logout_customer(
            db,
            request.cookies.get(_cookie_name()),
            access_token=access_token,
        )
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.logout.failed reason=revocation_error error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        )
    _clear_refresh_cookie(response)
    return CustomerMessageResponse(message="Signed out.")


@router.get("/auth/me", response_model=CustomerMeOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def customer_me(
    request: Request,
    context: dict = Depends(get_customer_context),
):
    return _customer_me_out(_account(context))


def _customer_me_out(account: CustomerAccount) -> CustomerMeOut:
    return CustomerMeOut(
        customer_id=account.id,
        email=account.email,
        full_name=account.full_name,
        email_verified=account.email_verified_at is not None,
        email_verified_at=account.email_verified_at,
        returning_customer=bool(account.returning_customer),
        theme_preference=account.theme_preference if account.theme_preference in ("dark", "light") else "dark",
        has_avatar=bool(account.avatar_data),
        avatar_updated_at=account.avatar_updated_at,
        is_active=bool(account.is_active),
        account_status="active" if account.is_active else "inactive",
        identity="customer",
        created_at=account.created_at,
    )


@router.patch("/auth/me", response_model=CustomerMeOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_customer_profile(
    request: Request,
    payload: CustomerProfileUpdateRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    """Updates the signed-in customer's own editable profile settings.

    Only the display name and portal theme preference can be changed. Email is
    the login/verification identity and stays read-only; password changes use
    their own current-password re-authentication flow. The endpoint never
    trusts a customer id/email from the browser.
    """
    _require_csrf(request, required=False)
    account = _account(context)
    if payload.full_name is None and payload.theme_preference is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No profile changes were supplied.",
        )
    if payload.full_name is not None:
        cleaned = " ".join(payload.full_name.split())
        if len(cleaned) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enter your full name (at least 2 characters).",
            )
        account.full_name = cleaned[:120]
    if payload.theme_preference is not None:
        account.theme_preference = payload.theme_preference
    try:
        db.commit()
        db.refresh(account)
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.profile.update_failed customer_id=%s error_type=%s",
            account.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Your profile could not be updated right now.",
        )
    logger.info("customer.profile.updated customer_id=%s", account.id)
    return _customer_me_out(account)


@router.post("/auth/change-password", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def change_customer_password(
    request: Request,
    payload: CustomerPasswordChangeRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    """Changes the signed-in customer's password after verifying the current one."""
    _require_csrf(request, required=False)
    account = _account(context)
    try:
        accounts.change_password(
            db,
            account=account,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except accounts.CustomerAccountError as exc:
        _raise_account_error(exc)
    try:
        sessions.revoke_other_sessions(db, account.id, context["session"].sid)
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.password.revoke_others_failed customer_id=%s error_type=%s",
            account.id,
            type(exc).__name__,
        )
    return CustomerMessageResponse(message="Your password was updated.")


# ---------------------------------------------------------------------------
# Customer profile avatar, sessions and safe account activity
# ---------------------------------------------------------------------------


@router.get("/auth/avatar")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_customer_avatar(
    request: Request,
    context: dict = Depends(get_customer_context),
):
    stored = avatar_module.avatar_storage.load(_account(context))
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found."
        )
    data, content_type = stored
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


@router.post("/auth/avatar", response_model=CustomerMeOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def upload_customer_avatar(
    request: Request,
    file: UploadFile = File(...),
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    account = _account(context)
    try:
        data, detected = avatar_module.read_validated_avatar(file)
    except avatar_module.CustomerAvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    avatar_module.avatar_storage.store(account, data, detected)
    try:
        db.commit()
        db.refresh(account)
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.avatar.update_failed customer_id=%s error_type=%s",
            account.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Your avatar could not be saved right now.",
        )
    logger.info("customer.avatar.updated customer_id=%s bytes=%s", account.id, len(data))
    return _customer_me_out(account)


@router.delete("/auth/avatar", response_model=CustomerMeOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_customer_avatar(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    account = _account(context)
    avatar_module.avatar_storage.remove(account)
    try:
        db.commit()
        db.refresh(account)
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.avatar.delete_failed customer_id=%s error_type=%s",
            account.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Your avatar could not be removed right now.",
        )
    logger.info("customer.avatar.deleted customer_id=%s", account.id)
    return _customer_me_out(account)


@router.get("/auth/sessions", response_model=List[CustomerSessionOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_customer_sessions(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    current_sid = context["session"].sid
    rows = sessions.list_active_sessions(db, _account(context).id)
    return [
        CustomerSessionOut(
            id=row.id,
            created_at=row.created_at,
            current=row.sid == current_sid,
        )
        for row in rows
    ]


@router.delete("/auth/sessions/{session_row_id}", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def revoke_customer_session(
    session_row_id: int,
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    try:
        count = sessions.revoke_session_by_id(
            db,
            _account(context).id,
            session_row_id,
            context["session"].sid,
        )
    except sessions.CustomerAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    return CustomerMessageResponse(message="Session signed out.", revoked_sessions=count)


@router.post("/auth/sessions/revoke-others", response_model=CustomerMessageResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def revoke_other_customer_sessions(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    _require_csrf(request, required=False)
    try:
        count = sessions.revoke_other_sessions(
            db, _account(context).id, context["session"].sid
        )
    except Exception as exc:
        db.rollback()
        logger.error(
            "customer.sessions.revoke_others_failed customer_id=%s error_type=%s",
            _account(context).id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Other sessions could not be signed out right now.",
        )
    message = (
        f"Signed out {count} other session{'s' if count != 1 else ''}."
        if count
        else "No other active sessions were found."
    )
    return CustomerMessageResponse(message=message, revoked_sessions=count)


@router.get("/auth/activity", response_model=List[CustomerActivityEventOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def customer_account_activity(
    request: Request,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    events = sessions.account_activity(
        db, _account(context), context["session"].sid
    )
    return [CustomerActivityEventOut(**event) for event in events]


# ---------------------------------------------------------------------------
# Company directory
# ---------------------------------------------------------------------------


def _safe_channel(status: Optional[str], value: Optional[str], *, allowed: tuple) -> tuple:
    text = (value or "").strip() if isinstance(value, str) else ""
    normalized = (status or "").strip().lower()
    if text and normalized in allowed:
        return normalized, text
    return "not_provided", None


def _summary(company: Company) -> CompanySummaryOut:
    website_status, website_url = _safe_channel(
        getattr(company, "website_status", None),
        company.website,
        allowed=("verified",),
    )
    email_status, contact_email = _safe_channel(
        getattr(company, "email_status", None),
        company.support_email,
        allowed=("verified",),
    )
    phone_status, phone = _safe_channel(
        getattr(company, "phone_status", None),
        company.support_phone,
        allowed=("verified",),
    )
    location_status, location = _safe_channel(
        getattr(company, "location_status", None),
        company.location,
        allowed=("verified", "city_only"),
    )
    return CompanySummaryOut(
        id=company.id,
        name=company.name,
        slug=company.slug,
        tagline=company.tagline,
        description=company.description,
        industry=company.industry,
        founded_year=company.founded_year,
        location=location,
        location_status=location_status,
        website_url=website_url,
        website_status=website_status,
        contact_email=contact_email,
        email_status=email_status,
        phone=phone,
        phone_status=phone_status,
        website=website_url,
        support_email=contact_email,
        support_phone=phone,
        owner_name=company.owner_name,
        owner_role=company.owner_role,
        owner_bio=company.owner_bio,
    )


def _package_out(
    package: CompanyPackage, *, service_name: str
) -> CompanyPackageOut:
    quote_based = bool(package.is_quote_based)
    price_cents = package.price_cents
    if quote_based:
        if price_cents is not None:
            raise HTTPException(
                status_code=500,
                detail="Catalogue pricing data is currently unavailable.",
            )
    elif price_cents is None or int(price_cents) <= 0:
        raise HTTPException(
            status_code=500,
            detail="Catalogue pricing data is currently unavailable.",
        )
    return CompanyPackageOut(
        id=package.id,
        code=package.code,
        name=package.name,
        description=package.description,
        price_cents=price_cents,
        currency=package.currency,
        service_id=package.service_id,
        service_name=service_name,
        features=json_list(package.features),
        deliverables=json_list(package.deliverables),
        duration=package.duration,
        revisions=package.revisions,
        requirements=json_list(package.requirements),
        terms=package.terms,
        pricing_note=package.pricing_note,
        is_quote_based=quote_based,
    )


def _service_out(
    service: CompanyService, packages: List[CompanyPackageOut]
) -> CompanyServiceOut:
    return CompanyServiceOut(
        id=service.id,
        code=service.code,
        name=service.name,
        description=service.description,
        full_description=service.full_description,
        category=service.category,
        features=json_list(service.features),
        deliverables=json_list(service.deliverables),
        duration=service.duration,
        requirements=json_list(service.requirements),
        terms=service.terms,
        price_note=service.price_note,
        is_quote_based=bool(service.is_quote_based),
        packages=packages,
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
        _package_out(
            package, service_name=service_names.get(package.service_id, "")
        )
        for package in package_rows
    ]
    by_service: Dict[int, List[CompanyPackageOut]] = {}
    for package in packages:
        by_service.setdefault(package.service_id, []).append(package)
    return CompanyDetailOut(
        **_summary(company).model_dump(),
        about=company.about,
        mission=company.mission,
        vision=company.vision,
        packages=packages,
        services=[
            _service_out(service, by_service.get(service.id, []))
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
        testimonials=[
            CompanyTestimonialOut(
                id=item.id,
                author_name=item.author_name,
                author_role=item.author_role,
                title=item.title,
                content=item.content,
                rating=item.rating,
            )
            for item in company_testimonials(db, company.id)
        ],
        requirement_questions=company_requirement_questions(company.slug),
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
        status=relationship.status,
        code_verified=relationship.code_verified_at is not None,
        code_verified_at=relationship.code_verified_at,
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
        db, _account(context), company.id, payload.customer_code, mark_verified=True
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


def _raise_conversation_error(exc: conversations.ConversationError):
    raise HTTPException(status_code=exc.status_code, detail=exc.detail)


# ---------------------------------------------------------------------------
# Persistent conversations
# ---------------------------------------------------------------------------


def _conversation_out(
    db: Session, conversation
) -> CustomerConversationOut:
    company_name = None
    if conversation.company_id is not None:
        company = get_demo_company(db, conversation.company_id)
        company_name = company.name if company is not None else None
    return CustomerConversationOut(
        **conversations.serialize_conversation(conversation, company_name)
    )


@router.get("/conversations", response_model=CustomerConversationListOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_customer_conversations(
    request: Request,
    assistant_type: Optional[str] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = 30,
    offset: int = 0,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    if assistant_type is not None and assistant_type not in conversations.ASSISTANT_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported assistant type.")
    items, total, has_more = conversations.list_conversations(
        db,
        account,
        assistant_type=assistant_type,
        company_id=company_id,
        search=(search or "")[:100],
        limit=limit,
        offset=offset,
    )
    return CustomerConversationListOut(
        conversations=[CustomerConversationOut(**item) for item in items],
        total=total,
        has_more=has_more,
    )


@router.post(
    "/conversations",
    response_model=CustomerConversationOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_customer_conversation(
    request: Request,
    payload: CustomerConversationCreateRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    company = None
    relationship = None
    if payload.assistant_type == conversations.ASSISTANT_COMPANY_SUPPORT:
        if payload.company_id is None:
            raise HTTPException(status_code=422, detail="A company is required for company support.")
        company = get_demo_company(db, payload.company_id)
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found.")
        # General support works without a relationship; only look one up and
        # never create it from a chat action.
        relationship = relationships.get_relationship(db, account, company.id)
    elif payload.company_id is not None:
        raise HTTPException(
            status_code=422,
            detail="General assistant conversations cannot be company-scoped.",
        )
    try:
        conversation = conversations.create_conversation(
            db,
            account,
            assistant_type=payload.assistant_type,
            company=company,
            relationship=relationship,
        )
    except conversations.ConversationError as exc:
        _raise_conversation_error(exc)
    return _conversation_out(db, conversation)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=CustomerConversationDetailOut,
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_customer_conversation_messages(
    request: Request,
    conversation_id: str,
    limit: int = 30,
    before_id: Optional[int] = None,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    conversation = conversations.get_conversation_for_account(db, account, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    page = conversations.conversation_messages_page(
        db, conversation, limit=limit, before_id=before_id
    )
    return CustomerConversationDetailOut(
        conversation=_conversation_out(db, conversation),
        messages=page["messages"],
        has_more=page["has_more"],
        next_before_id=page["next_before_id"],
        total_messages=page["total_messages"],
    )


@router.patch(
    "/conversations/{conversation_id}", response_model=CustomerConversationOut
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def rename_customer_conversation(
    request: Request,
    conversation_id: str,
    payload: CustomerConversationRenameRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    conversation = conversations.get_conversation_for_account(db, account, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    from app.customers.conversation_titles import sanitize_manual_title

    title = sanitize_manual_title(payload.title)
    if not title:
        raise HTTPException(status_code=422, detail="Enter a valid conversation title.")
    conversation = conversations.rename_conversation(db, conversation, title)
    return _conversation_out(db, conversation)


@router.delete(
    "/conversations/{conversation_id}",
    response_model=CustomerConversationDeleteResponse,
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_customer_conversation(
    request: Request,
    conversation_id: str,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    try:
        conversations.delete_conversation(db, account, conversation_id)
    except conversations.ConversationError as exc:
        _raise_conversation_error(exc)
    return CustomerConversationDeleteResponse(
        deleted=True, conversation_id=conversation_id
    )


@router.post("/discovery", response_model=CustomerDiscoveryResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def discover_companies(
    request: Request,
    payload: CustomerDiscoveryRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    conversation = None
    if payload.conversation_id:
        try:
            conversation = conversations.require_general_conversation(
                db, account, payload.conversation_id
            )
        except conversations.ConversationError as exc:
            _raise_conversation_error(exc)
    if conversation is None:
        # Legacy stateless endpoint: preserve existing behaviour for callers
        # that do not opt in to persisted conversations.
        try:
            return CustomerDiscoveryResponse(
                **answer_discovery(db, payload.message, payload.history)
            )
        except LLMError as exc:
            raise _llm_http_error(exc)

    # Persisted conversation: history comes from this conversation only, never
    # from client-supplied history.
    history = conversations.general_history_for_llm(db, conversation, limit=10)
    conversations.record_message(
        db, conversation, role="user", content=payload.message, commit=True
    )
    try:
        result = answer_discovery(db, payload.message, history or None)
    except LLMError as exc:
        raise _llm_http_error(exc)
    conversations.record_message(
        db,
        conversation,
        role="assistant",
        content=result["answer"],
        intent="discovery",
        commit=True,
    )
    db.refresh(conversation)
    return CustomerDiscoveryResponse(
        **result,
        conversation_id=conversation.id,
        title=conversation.title,
    )


@router.post("/discovery/stream")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def discover_companies_stream(
    request: Request,
    payload: CustomerDiscoveryRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    """NDJSON stream for the general discovery assistant with persistence."""
    account = _account(context)
    conversation = None
    if payload.conversation_id:
        try:
            conversation = conversations.require_general_conversation(
                db, account, payload.conversation_id
            )
        except conversations.ConversationError as exc:
            _raise_conversation_error(exc)
    account_id = account.id
    conversation_id = conversation.id if conversation is not None else None
    message = payload.message

    def event_stream():
        stream_db = SessionLocal()
        try:
            stream_account = (
                stream_db.query(CustomerAccount)
                .filter(CustomerAccount.id == account_id)
                .first()
            )
            if stream_account is None:
                yield support._sse_event(
                    {
                        "type": "error",
                        "code": "not_found",
                        "detail": "This conversation is no longer available.",
                    }
                )
                return
            try:
                if conversation_id:
                    stream_conversation = conversations.require_general_conversation(
                        stream_db, stream_account, conversation_id
                    )
                else:
                    stream_conversation = conversations.create_conversation(
                        stream_db,
                        stream_account,
                        assistant_type=conversations.ASSISTANT_GENERAL,
                        commit=False,
                    )
            except conversations.ConversationError as exc:
                yield support._sse_event(
                    {"type": "error", "code": "not_found", "detail": exc.detail}
                )
                return
            history = conversations.general_history_for_llm(
                stream_db, stream_conversation, limit=10
            )
            conversations.record_message(
                stream_db,
                stream_conversation,
                role="user",
                content=message,
                commit=True,
            )
            stream_db.refresh(stream_conversation)
            yield support._sse_event(
                {
                    "type": "meta",
                    "conversation_id": stream_conversation.id,
                    "title": stream_conversation.title,
                }
            )
            result = answer_discovery(stream_db, message, history or None)
            answer = result.get("answer") or ""
            if not answer.strip():
                raise RuntimeError("Discovery assistant returned an empty response.")
            conversations.record_message(
                stream_db,
                stream_conversation,
                role="assistant",
                content=answer,
                intent="discovery",
                commit=True,
            )
            yield support._sse_event({"type": "delta", "content": answer})
            yield support._sse_event(
                {
                    "type": "done",
                    "conversation_id": stream_conversation.id,
                    "title": stream_conversation.title,
                    "intent": "discovery",
                    "recommendations": result.get("recommendations", []),
                    "model": result.get("model"),
                    "latency_ms": result.get("latency_ms"),
                }
            )
        except Exception:  # pragma: no cover - defensive boundary
            logger.exception("customer.discovery.stream_failed")
            try:
                stream_db.rollback()
            except Exception:
                pass
            yield support._sse_event(
                {
                    "type": "error",
                    "code": "stream_failed",
                    "detail": "The assistant response was interrupted. Please try again.",
                }
            )
        finally:
            stream_db.close()

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Orders and quotations (customer-owned, company-scoped)
# ---------------------------------------------------------------------------


def _raise_order_error(exc: orders_module.OrderError):
    raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _order_out(db: Session, order) -> CustomerOrderOut:
    return CustomerOrderOut(**orders_module.serialize_order(db, order))


@router.get("/orders", response_model=List[CustomerOrderSummaryOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_customer_orders(
    request: Request,
    company_id: Optional[int] = None,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    rows = orders_module.list_customer_orders(db, account, company_id=company_id)
    return [
        CustomerOrderSummaryOut(**orders_module.serialize_order_summary(db, row))
        for row in rows
    ]


@router.post(
    "/orders", response_model=CustomerOrderOut, status_code=status.HTTP_201_CREATED
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_customer_order(
    request: Request,
    payload: CustomerOrderCreateRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    company = get_demo_company(db, payload.company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    try:
        relationship = relationships.get_or_create_relationship(db, account, company)
    except relationships.CustomerRelationshipError as exc:
        _raise_relationship_error(exc)
    try:
        order = orders_module.create_order(
            db,
            account=account,
            company=company,
            relationship=relationship,
            package_id=payload.package_id,
            service_id=payload.service_id,
            requirements=payload.requirements,
            customer_notes=payload.customer_notes,
            request_quotation=payload.request_quotation,
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _order_out(db, order)


@router.get("/orders/{order_id}", response_model=CustomerOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_customer_order(
    request: Request,
    order_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    order = orders_module.get_customer_order(db, _account(context), order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _order_out(db, order)


@router.post("/orders/{order_id}/confirm", response_model=CustomerOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def confirm_customer_order(
    request: Request,
    order_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    order = orders_module.get_customer_order(db, account, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.confirm_customer_order(db, account, order)
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _order_out(db, order)


@router.put("/orders/{order_id}/requirements", response_model=CustomerOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_customer_order_requirements(
    request: Request,
    order_id: int,
    payload: CustomerOrderRequirementsRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    order = orders_module.get_customer_order(db, account, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.update_order_requirements(
            db,
            account,
            order,
            requirements=payload.requirements,
            customer_notes=payload.customer_notes,
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _order_out(db, order)


@router.post("/orders/{order_id}/cancel", response_model=CustomerOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def cancel_customer_order(
    request: Request,
    order_id: int,
    payload: Optional[CustomerOrderCancelRequest] = None,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    order = orders_module.get_customer_order(db, account, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.cancel_customer_order(
            db, account, order, reason=payload.reason if payload else None
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _order_out(db, order)


@router.post("/orders/{order_id}/accept-quotation", response_model=CustomerOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def accept_customer_quotation(
    request: Request,
    order_id: int,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    order = orders_module.get_customer_order(db, account, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.accept_quotation(db, account, order)
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _order_out(db, order)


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
    # General support works for any signed-in customer without a relationship
    # or customer code. A relationship is only looked up, never auto-created.
    relationship = relationships.get_relationship(db, account, company.id)
    verified = relationships.is_code_verified(relationship)
    if payload.customer_code:
        # Backend-only verification: code + company + authenticated owner.
        matched = relationships.verify_customer_code(
            db, account, company.id, payload.customer_code, mark_verified=True
        )
        verified = matched is not None
        if matched is not None:
            relationship = matched
    conversation = None
    if payload.conversation_id:
        try:
            conversation = conversations.require_company_conversation(
                db, account, company, payload.conversation_id
            )
        except conversations.ConversationError as exc:
            _raise_conversation_error(exc)
    try:
        result = support.process_support_message(
            db,
            account=account,
            company=company,
            relationship=relationship,
            message=payload.message,
            verified=verified,
            conversation=conversation,
        )
    except LLMError as exc:
        db.rollback()
        raise _llm_http_error(exc)
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    logger.info(
        "customer.support.replied company_id=%s customer_account_id=%s verified=%s intent=%s latency_ms=%s",
        company.id,
        account.id,
        verified,
        result.get("intent"),
        result.get("latency_ms"),
    )
    order_payload = result.get("order")
    return CustomerSupportResponse(
        response=result["response"],
        verified=verified,
        conversation_id=result["conversation"].id,
        title=result["conversation"].title,
        company_id=company.id,
        company_name=company.name,
        intent=result.get("intent"),
        order=CustomerOrderOut(**order_payload) if order_payload else None,
        model=result.get("model"),
        latency_ms=result.get("latency_ms"),
        actions=result.get("actions", []),
    )


@router.post("/companies/{company_id}/support/stream")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def company_support_stream(
    request: Request,
    company_id: int,
    payload: CustomerSupportRequest,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    """Streams NDJSON events (meta, delta, done/error) for the support chat."""
    account = _account(context)
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    relationship = relationships.get_relationship(db, account, company.id)
    verified = relationships.is_code_verified(relationship)
    if payload.customer_code:
        matched = relationships.verify_customer_code(
            db, account, company.id, payload.customer_code, mark_verified=True
        )
        verified = matched is not None
        if matched is not None:
            relationship = matched
    conversation_id = None
    if payload.conversation_id:
        try:
            requested = conversations.require_company_conversation(
                db, account, company, payload.conversation_id
            )
        except conversations.ConversationError as exc:
            _raise_conversation_error(exc)
        conversation_id = requested.id
    account_id = account.id
    relationship_id = relationship.id if relationship is not None else None
    message = payload.message

    def event_stream():
        stream_db = SessionLocal()
        try:
            stream_account = (
                stream_db.query(CustomerAccount)
                .filter(CustomerAccount.id == account_id)
                .first()
            )
            stream_company = get_demo_company(stream_db, company_id)
            stream_relationship = None
            if relationship_id is not None:
                stream_relationship = (
                    stream_db.query(CustomerCompanyRelationship)
                    .filter(
                        CustomerCompanyRelationship.id == relationship_id,
                        CustomerCompanyRelationship.customer_account_id == account_id,
                        CustomerCompanyRelationship.company_id == company_id,
                    )
                    .first()
                )
            if stream_account is None or stream_company is None:
                yield support._sse_event(
                    {
                        "type": "error",
                        "code": "not_found",
                        "detail": "This company conversation is no longer available.",
                    }
                )
                return
            try:
                yield from support.stream_support_events(
                    stream_db,
                    account=stream_account,
                    company=stream_company,
                    relationship=stream_relationship,
                    message=message,
                    verified=verified,
                    conversation_id=conversation_id,
                )
            except orders_module.OrderError as exc:
                stream_db.rollback()
                yield support._sse_event(
                    {"type": "error", "code": "order_error", "detail": str(exc)}
                )
            except Exception:  # pragma: no cover - defensive boundary
                logger.exception("customer.support.stream_failed company_id=%s", company_id)
                stream_db.rollback()
                yield support._sse_event(
                    {
                        "type": "error",
                        "code": "stream_failed",
                        "detail": "The assistant response failed. Please try again.",
                    }
                )
        finally:
            stream_db.close()

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/companies/{company_id}/support/history", response_model=CustomerSupportHistoryOut
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def company_support_history(
    request: Request,
    company_id: int,
    conversation_id: Optional[str] = None,
    context: dict = Depends(get_customer_context),
    db: Session = Depends(get_db),
):
    account = _account(context)
    company = get_demo_company(db, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    relationship = relationships.get_relationship(db, account, company.id)
    conversation = None
    if conversation_id:
        try:
            conversation = conversations.require_company_conversation(
                db, account, company, conversation_id
            )
        except conversations.ConversationError as exc:
            _raise_conversation_error(exc)
    return CustomerSupportHistoryOut(
        messages=support.conversation_history(
            db, account, company, relationship, conversation=conversation
        )
    )
