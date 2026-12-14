import secrets
import logging
import requests
from fastapi import Depends, FastAPI, HTTPException, status, Security, Request
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.database import engine, get_db, Base
from app.config import settings, validate_startup_configuration
from app.models import Customer, Product, Order, OrderItem, SupportFAQ, Company
from app.schemas import SupportRequest, SupportResponse, ClientSupportRequest, ClientSupportResponse
from app.auth_routes import router as auth_router
from app.services import (
    handle_order_issue,
    handle_refund_request,
    handle_product_inquiry,
    handle_delivery_issue,
    handle_general_support,
)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Fail closed in production if authentication configuration is unsafe; warn in
# development (auth endpoints return 503 rather than leaking an internal 500).
_startup_config_problems = validate_startup_configuration()
if _startup_config_problems:
    logger.warning(
        "Unsafe authentication configuration (auth endpoints will fail closed): %s",
        "; ".join(_startup_config_problems),
    )

# Ensure database tables are created on startup if not already created
Base.metadata.create_all(bind=engine)

# Shared rate limiter (defined in app.limiter so auth routes can reuse it)
from app.limiter import limiter
app = FastAPI(
    title="AI Customer Support System Backend",
    description="Backend API providing contextual database retrieval for n8n AI Customer Support workflow.",
    version="1.0.0",
)
app.state.limiter = limiter
app.include_router(auth_router)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS Configuration
origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,  # Required for the HttpOnly refresh-token cookie
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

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

@app.post("/api/support/message", response_model=ClientSupportResponse, tags=["Support"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def process_customer_message(
    request: Request,
    payload: ClientSupportRequest
):
    """
    Frontend gateway endpoint. Proxies requests to n8n workflow server-side.
    Ensures n8n credentials/URL are never exposed to the browser.
    """
    logger.info(f"Gateway received message. Category hint: {payload.category}")

    if not settings.n8n_webhook_url:
        logger.error("N8N_WEBHOOK_URL is not configured.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Support service temporarily unavailable."
        )

    try:
        response = requests.post(
            settings.n8n_webhook_url,
            json=payload.model_dump(),
            timeout=45
        )

        if not response.ok:
            logger.error(f"n8n responded with error: {response.status_code}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to communicate with support automation service."
            )

        data = response.json()

        return ClientSupportResponse(
            success=True,
            category=data.get("category", payload.category),
            response=data.get("response") or data.get("output") or data.get("message") or "No response from assistant.",
            context_type=data.get("context_type") or data.get("contextType"),
            requires_human_review=data.get("requires_human_review") or data.get("requiresHumanReview") or False
        )

    except requests.exceptions.Timeout:
        logger.error("Timeout connecting to n8n webhook.")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Support service timed out. Please try again later."
        )
    except Exception as e:
        logger.error(f"Error proxying request to n8n: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error processing support message."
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
    logger.info(f"Processing support context for category: {cat}, OrderID: {payload.order_id}")

    try:
        # Trusted server-side tenant resolution (Temporary boundary prior to full
        # tenant-scoped authentication tokens on this endpoint).
        # We NEVER trust client-supplied company_id. Company context is derived
        # from verified record ownership (order_id/customer_id). Unknown
        # client-supplied identifiers must never silently fall back to an
        # arbitrary tenant.
        company_id = None
        if payload.order_id:
            order_obj = db.query(Order).filter(Order.order_id == payload.order_id).first()
            if order_obj:
                company_id = order_obj.company_id
        if company_id is None and payload.customer_id:
            cust_obj = db.query(Customer).filter(Customer.customer_id == payload.customer_id).first()
            if cust_obj:
                company_id = cust_obj.company_id

        if company_id is None:
            if payload.order_id or payload.customer_id:
                logger.warning(
                    "Support context rejected: unknown client-supplied identifier for category %s",
                    cat,
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unknown customer or order identifier.",
                )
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
