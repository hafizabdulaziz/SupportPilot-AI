import secrets
import logging
from fastapi import Depends, FastAPI, HTTPException, status, Security
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database import engine, get_db, Base
from app.config import settings
from app.models import Customer, Product, Order, OrderItem, SupportFAQ
from app.schemas import SupportRequest, SupportResponse
from app.services import (
    handle_order_issue,
    handle_refund_request,
    handle_product_inquiry,
    handle_delivery_issue,
    handle_general_support,
)

logger = logging.getLogger(__name__)

# Ensure database tables are created on startup if not already created
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="AI Customer Support System Backend",
    description="Backend API providing contextual database retrieval for n8n AI Customer Support workflow.",
    version="1.0.0",
)

# API Key Security Scheme using X-API-Key header
API_KEY_HEADER_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_HEADER_NAME, auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)) -> str:
    if not settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server configuration error: API key is not configured."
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
    except Exception:
        db_status = "degraded"  # Exposes no sensitive internal exception details

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "app_name": "AI Customer Support Backend",
        "database_status": db_status,
    }

@app.post("/api/support/context", response_model=SupportResponse, tags=["Support"])
def get_support_context(
    payload: SupportRequest,
    db: Session = Depends(get_db),
    api_key: str = Depends(verify_api_key)
):
    cat = payload.category.lower()

    try:
        if cat == "order_issue":
            res = handle_order_issue(db, payload.customer_id, payload.order_id, payload.customer_message)
        elif cat == "refund_request":
            res = handle_refund_request(db, payload.customer_id, payload.order_id, payload.customer_message)
        elif cat == "product_inquiry":
            res = handle_product_inquiry(db, payload.customer_id, payload.order_id, payload.customer_message)
        elif cat == "delivery_issue":
            res = handle_delivery_issue(db, payload.customer_id, payload.order_id, payload.customer_message)
        elif cat == "general_support":
            res = handle_general_support(db, payload.customer_id, payload.order_id, payload.customer_message)
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported category: {cat}"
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
        logger.exception("Unexpected error processing support context: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error processing support context."
        )
