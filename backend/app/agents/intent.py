"""Deterministic, provider-independent support intent classification.

The n8n workflow can still call Ollama for its own AI classification on the
legacy gateway path. The agent orchestrator keeps routing deterministic and
local so it is fast, testable, free and not coupled to any AI provider.
"""

from __future__ import annotations

from app.schemas import VALID_CATEGORIES


def normalize_category(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned if cleaned in VALID_CATEGORIES else None


_KEYWORD_RULES = (
    (
        "refund_request",
        (
            "refund",
            "money back",
            "reimbursement",
            "chargeback",
            "return the",
            "return item",
            "return this",
            "want to return",
            "request a return",
            "damaged",
        ),
    ),
    (
        "delivery_issue",
        (
            "delivery",
            "deliver",
            "shipping",
            "shipment",
            "shipped",
            "tracking",
            "track ",
            "track?",
            "courier",
            "package",
            "arrive",
        ),
    ),
    (
        "order_issue",
        (
            "my order",
            "order #",
            "order id",
            "order status",
            "where is my order",
            "modify",
            "cancel",
            "wrong item",
            "order details",
        ),
    ),
    (
        "product_inquiry",
        (
            "product",
            "price",
            "pricing",
            "stock",
            "availability",
            "warranty",
            "spec",
            "compat",
            "feature",
            "recommend",
            "compare",
            "headphones",
            "keyboard",
            "monitor",
        ),
    ),
)


def classify_intent(message: str) -> str:
    """Maps a customer message to one of the existing support categories."""
    text = (message or "").strip().lower()
    for category, keywords in _KEYWORD_RULES:
        if any(keyword in text for keyword in keywords):
            return category
    return "general_support"
