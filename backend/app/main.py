import secrets
import logging
import time
import uuid
from fastapi import Depends, FastAPI, HTTPException, status, Security, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from limits.errors import StorageError
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.database import engine, get_db, Base
from app.config import settings, validate_startup_configuration
from app.models import Customer, Product, Order, OrderItem, SupportFAQ, Company
from app.schemas import SupportRequest, SupportResponse, ClientSupportRequest, ClientSupportResponse
from app.auth_routes import router as auth_router, get_auth_context
from app.agent_routes import router as agent_router
from app.knowledge_routes import router as knowledge_router
from app.integration_routes import router as integration_router
from app.automation_routes import router as automation_router
from app.webhook_routes import manage_router as webhook_manage_router
from app.webhook_routes import inbound_router as webhook_inbound_router
from app.company_routes import router as company_router
from app.dashboard_routes import router as dashboard_router
from app.ai_routes import router as ai_router
from app.conversation_routes import memory_router, router as conversation_router
from app.profile_routes import router as profile_router
from app.invitation_routes import router as invitation_router
from app.customer_routes import router as customer_router
from app.order_routes import router as order_router
from app.n8n_client import (
    N8NConfigurationError,
    N8NInvalidResponseError,
    N8NTimeoutError,
    N8NUnavailableError,
    invoke_support_workflow,
)
from app.services import (
    handle_order_issue,
    handle_refund_request,
    handle_product_inquiry,
    handle_delivery_issue,
    handle_general_support,
)

# Configure logging (structured JSON available for production via LOG_FORMAT).
from app.observability import (  # noqa: E402 - logging must be configured early
    REQUEST_ID_HEADER,
    configure_logging,
    new_request_id,
    request_id_var,
    sanitize_request_id,
)

configure_logging(settings.log_level, settings.log_format)
logger = logging.getLogger(__name__)

# Fail closed in production if authentication configuration is unsafe; warn in
# development (auth endpoints return 503 rather than leaking an internal 500).
_startup_config_problems = validate_startup_configuration()
if _startup_config_problems:
    logger.warning(
        "Unsafe authentication configuration (auth endpoints will fail closed): %s",
        "; ".join(_startup_config_problems),
    )
for _production_warning in settings.production_warnings():
    logger.warning("production.readiness: %s", _production_warning)

# Schema lifecycle: development/test keep the convenient automatic table
# creation; production never creates or alters tables implicitly. Alembic is
# the single schema authority there (compose runs a one-shot `migrate` service
# before the backend; see backend/docs/DATABASE_MIGRATIONS.md).
from app.schema_revision import (  # noqa: E402 - schema decision is startup-only
    REVISION_OK,
    revision_status,
    schema_auto_creation_allowed,
)

if schema_auto_creation_allowed(settings.app_env) and settings.schema_auto_create:
    Base.metadata.create_all(bind=engine)
else:
    from app.database import SessionLocal

    try:
        with SessionLocal() as _schema_db:
            _schema_state = revision_status(_schema_db)
    except Exception:
        _schema_state = "unknown"
    if _schema_state != REVISION_OK:
        logger.warning(
            "production.schema.not_current status=%s: run 'alembic upgrade head' "
            "before accepting traffic (readiness will report not ready)",
            _schema_state,
        )

# Shared rate limiter (defined in app.limiter so auth routes can reuse it)
from app.limiter import limiter
app = FastAPI(
    title="AI Customer Support System Backend",
    description="Backend API providing contextual database retrieval for n8n AI Customer Support workflow.",
    version="1.0.0",
)
app.state.limiter = limiter
app.include_router(auth_router)
app.include_router(agent_router)
app.include_router(knowledge_router)
app.include_router(integration_router)
app.include_router(automation_router)
app.include_router(webhook_manage_router)
app.include_router(webhook_inbound_router)
app.include_router(company_router)
app.include_router(dashboard_router)
app.include_router(ai_router)
app.include_router(conversation_router)
app.include_router(memory_router)
app.include_router(profile_router)
app.include_router(invitation_router)
app.include_router(customer_router)
app.include_router(order_router)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(StorageError)
async def rate_limit_storage_unavailable(request: Request, exc: StorageError):
    """Fail closed when the shared rate-limit store is unavailable.

    Only the exception class is logged; the storage URI (which may contain a
    password) and driver error text are never returned or logged here.
    """
    logger.error(
        "rate_limit.storage_unavailable path=%s error_type=%s",
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Rate limiting service temporarily unavailable."},
    )

# CORS Configuration
origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,  # Required for the HttpOnly refresh-token cookie
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
    expose_headers=[
        REQUEST_ID_HEADER,
        "X-Customer-Auth-Code",
        "X-Company-Auth-Code",
        "Retry-After",
    ],
)


@app.middleware("http")
async def request_correlation_middleware(request: Request, call_next):
    """Assigns a validated request id, returns it in a header and logs timing.

    Only the URL path is logged (never the query string), and the id is
    sanitized so client input cannot inject log lines or huge values.
    """
    request_id = sanitize_request_id(request.headers.get(REQUEST_ID_HEADER)) or new_request_id()
    token = request_id_var.set(request_id)
    started = time.perf_counter()
    request.state.started_perf = started
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request.failed method=%s path=%s", request.method, request.url.path
        )
        request_id_var.reset(token)
        raise
    duration_ms = int((time.perf_counter() - started) * 1000)
    response.headers[REQUEST_ID_HEADER] = request_id
    logger.info(
        "request.completed method=%s path=%s status=%s duration_ms=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    request_id_var.reset(token)
    return response

# API Key Security Scheme using X-API-Key header
API_KEY_HEADER_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_HEADER_NAME, auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)) -> str:
    if not settings.api_key:
        logger.error("API_KEY is not configured in environment settings.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server configuration error."
        )
    if not api_key or not secrets.compare_digest(api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key."
        )
    return api_key

@app.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        logger.error("Database health check failed.")
        db_status = "degraded"

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "app_name": "AI Customer Support Backend",
        "database_status": db_status,
    }


@app.get("/health/live", tags=["Health"])
def liveness_check():
    """Liveness only: the process is up. No dependencies are checked."""
    return {"status": "alive"}


@app.get("/health/ready", tags=["Health"])
def readiness_check(db: Session = Depends(get_db)):
    """Readiness: database connectivity plus (in production) schema revision.

    Responses are deliberately generic and never include database URLs,
    revision ids or exception text.
    """
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.warning("health.readiness.database_unavailable")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "database_status": "unavailable"},
        )
    if settings.is_production():
        schema_state = revision_status(db)
        if schema_state != REVISION_OK:
            logger.warning("health.readiness.schema_not_current status=%s", schema_state)
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "schema_status": "not_current"},
            )
    return {"status": "ready", "database_status": "connected"}

@app.post("/api/support/message", response_model=ClientSupportResponse, tags=["Support"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def process_customer_message(
    request: Request,
    payload: ClientSupportRequest,
    context: dict = Depends(get_auth_context),
):
    """
    Authenticated workspace gateway. Forwards requests to the internal n8n
    workflow server-side with trusted company context. The browser never sees
    the n8n URL or credentials.
    """
    company = context["company"]
    user = context["user"]

    # The session is authoritative. A client-supplied company_id is never
    # forwarded; a mismatch fails closed instead of being silently ignored.
    if payload.company_id is not None and payload.company_id != company.id:
        logger.warning(
            "support.gateway.company_mismatch user_id=%s session_company=%s requested_company=%s",
            user.id,
            company.id,
            payload.company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company context mismatch.",
        )

    request_id = uuid.uuid4().hex
    logger.info(
        "support.gateway.request user_id=%s company_id=%s request_id=%s",
        user.id,
        company.id,
        request_id,
    )

    try:
        data = invoke_support_workflow(
            {
                "category": payload.category,
                "customer_message": payload.customer_message,
                "customer_id": payload.customer_id,
                "order_id": payload.order_id,
            },
            company_id=company.id,
            user_id=user.id,
            request_id=request_id,
        )
    except N8NConfigurationError:
        logger.error("support.gateway.configuration_error request_id=%s", request_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support service temporarily unavailable.",
        )
    except N8NTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Support service timed out. Please try again later.",
        )
    except N8NUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to communicate with support automation service.",
        )
    except N8NInvalidResponseError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Support automation returned an invalid response.",
        )

    return ClientSupportResponse(
        success=True,
        category=data.get("category", payload.category),
        response=data.get("response")
        or data.get("output")
        or data.get("message")
        or "No response from assistant.",
        context_type=data.get("context_type") or data.get("contextType"),
        requires_human_review=data.get("requires_human_review")
        or data.get("requiresHumanReview")
        or False,
    )

@app.post("/api/support/context", response_model=SupportResponse, tags=["Support"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def get_support_context(
    request: Request,
    payload: SupportRequest,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    cat = payload.category.lower()
    
    # Safe logging: log intent and order metadata but not full customer PII/message
    logger.info(
        "Processing support context category=%s order_id=%s request_id=%s",
        cat,
        payload.order_id,
        payload.request_id,
    )

    try:
        # Trusted server-side tenant resolution (Temporary boundary prior to full
        # tenant-scoped authentication tokens on this endpoint).
        # We NEVER trust client-supplied company_id as authorization. Company
        # context is derived from verified record ownership; an internal caller
        # may additionally constrain it, and a mismatch fails closed. Unknown
        # client-supplied identifiers must never silently fall back to an
        # arbitrary tenant.
        order_company_id = None
        if payload.order_id:
            order_rows = (
                db.query(Order)
                .filter(Order.order_id == payload.order_id)
                .limit(2)
                .all()
            )
            if len(order_rows) > 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Ambiguous order identifier; include company context.",
                )
            if order_rows:
                order_company_id = order_rows[0].company_id

        customer_company_id = None
        if payload.customer_id:
            customer_rows = (
                db.query(Customer)
                .filter(Customer.customer_id == payload.customer_id)
                .limit(2)
                .all()
            )
            if len(customer_rows) > 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Ambiguous customer identifier; include company context.",
                )
            if customer_rows:
                customer_company_id = customer_rows[0].company_id

        if (
            order_company_id is not None
            and customer_company_id is not None
            and order_company_id != customer_company_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Order and customer belong to different companies.",
            )

        resolved_company_id = order_company_id or customer_company_id

        if (payload.order_id or payload.customer_id) and resolved_company_id is None:
            logger.warning(
                "Support context rejected: unknown client-supplied identifier for category %s",
                cat,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unknown customer or order identifier.",
            )

        if payload.company_id is not None:
            requested_company = db.query(Company).filter(
                Company.id == payload.company_id,
                Company.status == "active",
            ).first()
            if requested_company is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unknown or inactive company context.",
                )
            if resolved_company_id is not None and resolved_company_id != payload.company_id:
                logger.warning(
                    "Support context rejected: company mismatch resolved=%s requested=%s",
                    resolved_company_id,
                    payload.company_id,
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Company context mismatch.",
                )
            company_id = payload.company_id
        else:
            company_id = resolved_company_id

        if company_id is None:
            # Legacy fallback for callers that provide neither identifiers nor
            # company context: only unambiguous single-company deployments are
            # accepted.
            active_companies = db.query(Company).filter(Company.status == "active").all()
            if len(active_companies) == 1:
                company_id = active_companies[0].id
            elif not active_companies:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No company context found."
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Company context required: provide order_id or customer_id.",
                )

        if cat == "order_issue":
            res = handle_order_issue(db, payload.customer_id, payload.order_id, payload.customer_message, company_id=company_id)
        elif cat == "refund_request":
            res = handle_refund_request(db, payload.customer_id, payload.order_id, payload.customer_message, company_id=company_id)
        elif cat == "product_inquiry":
            res = handle_product_inquiry(db, payload.customer_id, payload.order_id, payload.customer_message, company_id=company_id)
        elif cat == "delivery_issue":
            res = handle_delivery_issue(db, payload.customer_id, payload.order_id, payload.customer_message, company_id=company_id)
        elif cat == "general_support":
            res = handle_general_support(db, payload.customer_id, payload.order_id, payload.customer_message, company_id=company_id)
        else:
            # Should be caught by Pydantic validation but here for safety
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported category."
            )

        return SupportResponse(
            success=res["success"],
            category=cat,
            context_type=res["context_type"],
            context=res["context"],
            assistant_instructions=res["assistant_instructions"],
            requires_human_review=res["requires_human_review"],
            actions_performed=False
        )
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Unexpected error in support context retrieval for {cat}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error."
        )
