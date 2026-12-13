from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models import Customer, Order, Product, SupportFAQ


def get_order_with_verification(
    db: Session,
    order_id: Optional[str],
    customer_id: Optional[str],
    company_id: int
) -> Dict[str, Any]:

    if not order_id:
        return {
            "error": "Order ID is required for this inquiry type.",
            "order": None
        }

    # Strict tenant scoping: filter by both company_id and order_id
    order = db.query(Order).filter(
        Order.company_id == company_id,
        Order.order_id == order_id
    ).first()

    if not order:
        # Avoid leaking whether another company's order exists
        return {
            "error": f"Order with ID '{order_id}' was not found.",
            "order": None
        }

    if not customer_id:
        return {
            "error": "Customer ID is required to verify order ownership.",
            "order": None
        }

    if order.customer_id != customer_id:
        return {
            "error": "Customer ID mismatch. Order does not belong to the specified customer.",
            "order": None
        }

    return {
        "error": None,
        "order": order
    }


def handle_order_issue(
    db: Session,
    customer_id: Optional[str],
    order_id: Optional[str],
    message: str,
    company_id: int
) -> Dict[str, Any]:

    verification = get_order_with_verification(db, order_id, customer_id, company_id=company_id)

    if verification["error"]:
        return {
            "success": False,
            "context_type": "order_verification_failed",
            "context": {"error": verification["error"]},
            "assistant_instructions": (
                f"Inform the customer that their order could not be verified: "
                f"{verification['error']} Ask them to provide the correct Order ID "
                "and Customer ID."
            ),
            "requires_human_review": True
        }

    order = verification["order"]

    items_list = []

    for item in order.items:
        product = db.query(Product).filter(
            Product.company_id == company_id,
            Product.product_id == item.product_id
        ).first()

        items_list.append({
            "product_id": item.product_id,
            "product_name": product.name if product else "Unknown Product",
            "quantity": item.quantity,
            "unit_price": item.unit_price
        })

    can_modify = order.status.lower() == "processing"

    context = {
        "order_id": order.order_id,
        "customer_id": order.customer_id,
        "status": order.status,
        "delivery_status": order.delivery_status,
        "total_amount": order.total_amount,
        "currency": order.currency,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "estimated_delivery": (
            order.estimated_delivery.isoformat()
            if order.estimated_delivery else None
        ),
        "items": items_list,
        "modification_possible": can_modify,
        "modification_policy": (
            "Orders can be modified or cancelled only while status is 'processing'."
        )
    }

    instructions = (
        f"Order {order.order_id} is currently '{order.status}'. "
        f"{'Modification/cancellation is currently possible.' if can_modify else 'Order has already progressed past processing and cannot be directly modified.'} "
        "Do not make automatic changes or claim that any changes have been made. "
        "Advise the customer accordingly and recommend official support if assistance is required."
    )

    return {
        "success": True,
        "context_type": "order_details",
        "context": context,
        "assistant_instructions": instructions,
        "requires_human_review": not can_modify
    }


def handle_refund_request(
    db: Session,
    customer_id: Optional[str],
    order_id: Optional[str],
    message: str,
    company_id: int
) -> Dict[str, Any]:

    verification = get_order_with_verification(db, order_id, customer_id, company_id=company_id)

    if verification["error"]:
        return {
            "success": False,
            "context_type": "refund_verification_failed",
            "context": {"error": verification["error"]},
            "assistant_instructions": (
                f"Inform the customer that their order could not be verified "
                f"for refund evaluation: {verification['error']}"
            ),
            "requires_human_review": True
        }

    order = verification["order"]

    eligible = False
    reason = ""

    status_lower = order.status.lower()
    delivery_status_lower = order.delivery_status.lower()

    if status_lower == "cancelled":
        eligible = True
        reason = (
            "Order was cancelled. Full refund eligibility is confirmed "
            "by the current test policy."
        )

    elif delivery_status_lower == "delivered" and order.delivered_at:

        delivered_at = order.delivered_at

        if delivered_at.tzinfo is None:
            current_time = datetime.now(timezone.utc).replace(tzinfo=None)
        else:
            current_time = datetime.now(timezone.utc)

        days_since_delivery = (current_time - delivered_at).days

        if 0 <= days_since_delivery <= 30:
            eligible = True
            reason = (
                f"Order was delivered {days_since_delivery} days ago "
                "and falls within the 30-day refund policy window."
            )
        else:
            eligible = False
            reason = (
                f"Order was delivered {days_since_delivery} days ago, "
                "which is outside the valid 30-day refund window."
            )

    elif status_lower == "processing":
        eligible = True
        reason = (
            "Order is still processing and has not shipped yet. "
            "It is eligible for cancellation and refund evaluation."
        )

    else:
        eligible = False
        reason = (
            f"Order status is '{order.status}' and delivery status is "
            f"'{order.delivery_status}'. Manual review is required."
        )

    context = {
        "order_id": order.order_id,
        "customer_id": order.customer_id,
        "order_status": order.status,
        "delivery_status": order.delivery_status,
        "delivered_at": (
            order.delivered_at.isoformat()
            if order.delivered_at else None
        ),
        "total_amount": order.total_amount,
        "currency": order.currency,
        "refund_eligible": eligible,
        "eligibility_reason": reason,
        "policy": (
            "Refunds are accepted within 30 days of delivery or prior to shipment."
        )
    }

    instructions = (
        f"Refund evaluation for Order {order.order_id}: Eligible={eligible}. "
        f"Reason: {reason}. "
        "Do not issue refunds or claim that a refund was processed. "
        f"{'Inform the customer about the eligibility result and recommend official support for the next steps.' if eligible else 'Explain the eligibility result and recommend official support for further review.'}"
    )

    return {
        "success": True,
        "context_type": "refund_eligibility",
        "context": context,
        "assistant_instructions": instructions,
        "requires_human_review": not eligible
    }


def handle_product_inquiry(
    db: Session,
    customer_id: Optional[str],
    order_id: Optional[str],
    message: str,
    company_id: int
) -> Dict[str, Any]:

    query_text = message.lower()

    # Strict tenant scoping: filter products by company_id
    products = db.query(Product).filter(
        Product.company_id == company_id,
        Product.is_active == True
    ).all()

    matched_products = []

    for product in products:

        product_name = product.name.lower()
        product_id = product.product_id.lower()

        if product_name in query_text or product_id in query_text:
            matched_products.append(product)

    if not matched_products:

        matched_products = products[:5]

        search_note = (
            "No specific product match found in message. "
            "Showing active products for reference only."
        )

    else:

        search_note = (
            f"Found {len(matched_products)} matching product(s)."
        )

        matched_products = matched_products[:5]

    product_list = [
        {
            "product_id": product.product_id,
            "name": product.name,
            "description": product.description,
            "price": product.price,
            "currency": product.currency,
            "stock_quantity": product.stock_quantity,
            "in_stock": product.stock_quantity > 0
        }
        for product in matched_products
    ]

    context = {
        "search_query": message,
        "search_note": search_note,
        "products": product_list,
        "matched_count": len(product_list)
    }

    instructions = (
        "Present product details, pricing, currency and stock availability "
        "using the retrieved data only. "
        "Do not claim that a listed product is part of the customer's order "
        "unless order records explicitly confirm it. "
        "Do not invent product specifications, prices or availability."
    )

    return {
        "success": True,
        "context_type": "product_search_results",
        "context": context,
        "assistant_instructions": instructions,
        "requires_human_review": False
    }


def handle_delivery_issue(
    db: Session,
    customer_id: Optional[str],
    order_id: Optional[str],
    message: str,
    company_id: int
) -> Dict[str, Any]:

    verification = get_order_with_verification(db, order_id, customer_id, company_id=company_id)

    if verification["error"]:
        return {
            "success": False,
            "context_type": "delivery_verification_failed",
            "context": {"error": verification["error"]},
            "assistant_instructions": (
                f"Inform the customer that their delivery details could not "
                f"be verified: {verification['error']}"
            ),
            "requires_human_review": True
        }

    order = verification["order"]

    today = datetime.now().date()

    estimated_delivery = order.estimated_delivery

    estimate_expired = bool(
        estimated_delivery and estimated_delivery.date() < today
    )

    valid_estimate = (
        estimated_delivery.isoformat()
        if estimated_delivery and not estimate_expired
        else None
    )

    tracking_number = order.tracking_number or None

    needs_review = not tracking_number or estimate_expired

    context = {
        "order_id": order.order_id,
        "customer_id": order.customer_id,
        "status": order.status,
        "delivery_status": order.delivery_status,
        "tracking_number": tracking_number or "Not yet assigned",
        "estimated_delivery": valid_estimate,
        "estimate_expired": estimate_expired,
        "delivered_at": (
            order.delivered_at.isoformat()
            if order.delivered_at else None
        )
    }

    if estimate_expired:
        estimate_message = (
            "The previous estimated delivery date has passed. "
            "A new delivery estimate could not be confirmed. "
        )
    else:
        estimate_message = (
            f"Estimated delivery: {valid_estimate or 'Not yet confirmed'}. "
        )

    instructions = (
        f"Order {order.order_id} delivery status is '{order.delivery_status}'. "
        f"Tracking number: {context['tracking_number']}. "
        f"{estimate_message}"
        "Never invent tracking info, delivery dates or shipment progress. "
        "Do not claim that an update, investigation or contact with support has occurred. "
        "Clearly distinguish confirmed information from missing or outdated information. "
        f"{'Recommend contacting official support for assistance.' if needs_review else ''}"
    )

    return {
        "success": True,
        "context_type": "delivery_details",
        "context": context,
        "assistant_instructions": instructions,
        "requires_human_review": needs_review
    }


def handle_general_support(
    db: Session,
    customer_id: Optional[str],
    order_id: Optional[str],
    message: str,
    company_id: int
) -> Dict[str, Any]:

    query_text = message.lower()

    # Strict tenant scoping: filter FAQs by company_id
    faqs = db.query(SupportFAQ).filter(SupportFAQ.company_id == company_id).all()

    matched_faqs = []

    for faq in faqs:

        keywords = [
            keyword.strip().lower()
            for keyword in faq.keywords.split(",")
        ]

        if any(keyword in query_text for keyword in keywords) or (
            faq.question.lower() in query_text
        ):
            matched_faqs.append(faq)

    if not matched_faqs:

        matched_faqs = faqs[:3]

        search_note = (
            "No specific FAQ keyword match found. "
            "Providing general FAQs for reference."
        )

        requires_human = True

    else:

        search_note = (
            f"Found {len(matched_faqs)} relevant FAQ(s)."
        )

        requires_human = False

    faq_list = [
        {
            "category": faq.category,
            "question": faq.question,
            "answer": faq.answer
        }
        for faq in matched_faqs
    ]

    context = {
        "search_query": message,
        "search_note": search_note,
        "faqs": faq_list
    }

    instructions = (
        "Answer the customer's question using the retrieved FAQ information only. "
        "Do not invent policies or claim actions have been performed. "
        f"{'If no specific FAQ match was found, recommend official human support for further assistance.' if requires_human else ''}"
    )

    return {
        "success": True,
        "context_type": "faq_results",
        "context": context,
        "assistant_instructions": instructions,
        "requires_human_review": requires_human
    }
