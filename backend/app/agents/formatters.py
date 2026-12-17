"""Deterministic, grounded customer-response formatting.

The formatter turns verified tool output into a safe customer response. It
never invents data, never claims an action happened, and never mentions
internal instructions, tool names, IDs of other tenants or provider details.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from app.agents.tools import ToolOutput

_MAX_RESPONSE_CHARS = 4000
_MAX_DESCRIPTION_CHARS = 180


def _clip(text: str, limit: int = _MAX_RESPONSE_CHARS) -> str:
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _format_date(value: Any) -> str | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.strftime("%B %d, %Y")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.strftime("%B %d, %Y")
    except (TypeError, ValueError):
        return None


def _error_text(output: ToolOutput, default: str) -> str:
    error = output.context.get("error") if isinstance(output.context, dict) else None
    return str(error) if error else default


def format_order_response(output: ToolOutput) -> str:
    if not output.success:
        return _clip(
            "I could not verify that order: "
            f"{_error_text(output, 'the order details could not be found.')} "
            "Please provide the correct Order ID and Customer ID, or contact official support."
        )
    ctx = output.context
    items = ctx.get("items") or []
    item_bits: List[str] = []
    for item in items[:5]:
        name = item.get("product_name") or item.get("product_id") or "Item"
        quantity = item.get("quantity")
        item_bits.append(f"{name} x{quantity}" if quantity is not None else str(name))
    parts = [
        f"Order {ctx.get('order_id')} is currently '{ctx.get('status')}' "
        f"with delivery status '{ctx.get('delivery_status')}'."
    ]
    if item_bits:
        parts.append("Items: " + ", ".join(item_bits) + ".")
    if ctx.get("total_amount") is not None:
        parts.append(f"Total: {ctx.get('total_amount')} {ctx.get('currency', '')}.".strip())
    if ctx.get("modification_possible"):
        parts.append(
            "Because the order is still processing, it can still be modified or cancelled. "
            "I cannot make changes directly; please contact official support to proceed."
        )
    else:
        parts.append(
            "This order has already progressed past processing and cannot be modified directly. "
            "Please contact official support for further assistance."
        )
    if output.requires_human_review:
        parts.append("Official support follow-up is recommended.")
    return _clip(" ".join(parts))


def format_delivery_response(output: ToolOutput) -> str:
    if not output.success:
        return _clip(
            "I could not verify the delivery details: "
            f"{_error_text(output, 'the order could not be found.')} "
            "Please check the Order ID and Customer ID, or contact official support."
        )
    ctx = output.context
    parts = [
        f"Delivery status for order {ctx.get('order_id')} is '{ctx.get('delivery_status')}'."
    ]
    tracking = ctx.get("tracking_number")
    if tracking and str(tracking).lower() != "not yet assigned":
        parts.append(f"Tracking number: {tracking}.")
    else:
        parts.append("A tracking number has not been assigned yet.")

    estimated = _format_date(ctx.get("estimated_delivery"))
    if estimated:
        parts.append(f"Estimated delivery: {estimated}.")
    elif ctx.get("estimate_expired"):
        parts.append(
            "The previous estimated delivery date has passed and a new estimate is not confirmed."
        )
    else:
        parts.append("An estimated delivery date is not yet confirmed.")

    delivered = _format_date(ctx.get("delivered_at"))
    if delivered:
        parts.append(f"Delivered on {delivered}.")

    if output.requires_human_review:
        parts.append("Please contact official support for further assistance.")
    return _clip(" ".join(parts))


def format_refund_response(output: ToolOutput) -> str:
    if not output.success:
        return _clip(
            "I could not verify this order for refund evaluation: "
            f"{_error_text(output, 'the order could not be found.')} "
            "Please provide the correct Order ID and Customer ID, or contact official support."
        )
    ctx = output.context
    eligible = bool(ctx.get("refund_eligible"))
    reason = ctx.get("eligibility_reason") or "No additional reason was provided."
    policy = ctx.get("policy") or ""
    if eligible:
        parts = [
            f"Order {ctx.get('order_id')} is eligible for refund evaluation under the current policy.",
            f"Reason: {reason}",
        ]
        if policy:
            parts.append(f"Policy: {policy}")
        parts.append(
            "I cannot issue a refund directly. Please contact official support for the next steps."
        )
    else:
        parts = [
            f"Order {ctx.get('order_id')} is not currently eligible under the automated refund policy.",
            f"Reason: {reason}",
        ]
        if policy:
            parts.append(f"Policy: {policy}")
        parts.append("Please contact official support for manual review.")
    return _clip(" ".join(parts))


def format_product_response(output: ToolOutput) -> str:
    ctx = output.context
    note = ctx.get("search_note") or ""
    products = ctx.get("products") or []
    if not products:
        return _clip(note or "I could not find any active products matching your question.")
    lines: List[str] = []
    for product in products[:5]:
        name = product.get("name") or "Product"
        product_id = product.get("product_id") or ""
        price = product.get("price")
        currency = product.get("currency") or ""
        in_stock = product.get("in_stock")
        qty = product.get("stock_quantity")
        availability = (
            f"In stock ({qty} units)" if in_stock and qty is not None else
            ("In stock" if in_stock else "Out of stock")
        )
        description = product.get("description") or ""
        if len(description) > _MAX_DESCRIPTION_CHARS:
            description = description[:_MAX_DESCRIPTION_CHARS].rstrip() + "..."
        line = f"{name} ({product_id}): {price} {currency} — {availability}."
        if description:
            line += f" {description}"
        lines.append(line)
    prefix = f"{note} " if note else ""
    return _clip(prefix + " ".join(lines))


def format_faq_response(output: ToolOutput) -> str:
    ctx = output.context
    note = ctx.get("search_note") or ""
    faqs = ctx.get("faqs") or []
    if not faqs:
        base = note or (
            "I could not find a matching FAQ in this company's support knowledge."
        )
        if output.requires_human_review:
            base += " A human support follow-up may be needed."
        return _clip(base)
    lines = []
    for faq in faqs[:3]:
        question = faq.get("question") or ""
        answer = faq.get("answer") or ""
        if question and answer:
            lines.append(f"{question} {answer}")
        elif answer:
            lines.append(str(answer))
    prefix = f"{note} " if note else ""
    response = prefix + " ".join(lines)
    if output.requires_human_review:
        response += " Please contact official support for further assistance."
    return _clip(response)


FORMATTERS = {
    "lookup_order": format_order_response,
    "check_refund_eligibility": format_refund_response,
    "lookup_delivery": format_delivery_response,
    "search_products": format_product_response,
    "search_faqs": format_faq_response,
}
