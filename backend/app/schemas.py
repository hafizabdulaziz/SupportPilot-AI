from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

VALID_CATEGORIES = {
    "order_issue",
    "refund_request",
    "product_inquiry",
    "delivery_issue",
    "general_support",
}

class SupportRequest(BaseModel):
    category: str = Field(..., description="Support category classification")
    customer_message: str = Field(..., min_length=1, max_length=2000, description="Customer inquiry message")
    customer_id: Optional[str] = Field(None, max_length=50, description="Customer identifier e.g. CUST-1001")
    order_id: Optional[str] = Field(None, max_length=50, description="Order identifier e.g. ORD-1042")
    # Trusted company context supplied by the backend-to-n8n boundary. When
    # present it is only ever used to *constrain* the tenant resolved from
    # verified record ownership (or as an explicit context when no customer or
    # order identifier is supplied by the internal caller).
    company_id: Optional[int] = Field(None, gt=0)
    request_id: Optional[str] = Field(None, max_length=64)

    @field_validator("category")
    @classmethod
    def case_must_be_valid(cls, v: str) -> str:
        v_lower = v.strip().lower()
        if v_lower not in VALID_CATEGORIES:
            raise ValueError(f"Invalid category '{v}'. Must be one of: {list(VALID_CATEGORIES)}")
        return v_lower

    @field_validator("customer_message")
    @classmethod
    def message_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Customer message cannot be empty or whitespace.")
        return v.strip()


class SupportResponse(BaseModel):
    success: bool
    category: str
    context_type: str
    context: Dict[str, Any]
    assistant_instructions: str
    requires_human_review: bool
    actions_performed: bool = False


class ClientSupportRequest(BaseModel):
    customer_message: str = Field(..., min_length=1, max_length=2000)
    customer_id: Optional[str] = Field(None, max_length=50)
    order_id: Optional[str] = Field(None, max_length=50)
    category: str = Field("general_support", max_length=50)
    # Optional echo of the caller's belief about the active company. It is
    # never forwarded to n8n: the authenticated session is authoritative and a
    # mismatch is rejected.
    company_id: Optional[int] = Field(None, gt=0)


class ClientSupportResponse(BaseModel):
    success: bool
    category: str
    response: str
    context_type: Optional[str] = None
    requires_human_review: bool = False


# ---------------------------------------------------------------------------
# Authentication request/response schemas (Step 5.5 Milestone 3)
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    company_id: int


class SwitchCompanyRequest(BaseModel):
    company_id: int = Field(..., gt=0)


class CompanyMembershipOut(BaseModel):
    id: int
    user_id: int
    company_id: int
    role: str
    status: str


class AuthMeResponse(BaseModel):
    user_id: int
    email: str
    company_id: int
    company_name: str
    role: str
    memberships: List[CompanyMembershipOut]


class RefreshResponse(BaseModel):
    access_token: str
    company_id: int
