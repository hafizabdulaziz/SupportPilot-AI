import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from app.database import engine, SessionLocal, Base
from app.main import app
from app.config import settings
from app.models import Customer, Product, Order, OrderItem, SupportFAQ, Company

@pytest.fixture(autouse=True)
def test_setup():
    # Set a test API key for authentication tests
    settings.api_key = "test-secret-key"

    # Create tables on the shared database engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Clear tables to ensure isolated test state
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(Product).delete()
        db.query(Customer).delete()
        db.query(SupportFAQ).delete()
        db.query(Company).delete()
        db.commit()

        comp = Company(name="Test Company", slug="test-company", status="active")
        db.add(comp)
        db.flush()

        cust = Customer(company_id=comp.id, customer_id="CUST-1001", name="Test Customer")
        db.add(cust)

        prod = Product(
            company_id=comp.id,
            product_id="PROD-501",
            name="Test Headphones",
            description="High quality test headphones",
            price=100.0,
            currency="USD",
            stock_quantity=10,
            is_active=True
        )
        db.add(prod)

        order = Order(
            company_id=comp.id,
            order_id="ORD-1042",
            customer_id="CUST-1001",
            status="processing",
            delivery_status="pending",
            tracking_number=None,
            total_amount=100.0,
            currency="USD",
            estimated_delivery=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=3)
        )
        db.add(order)
        db.flush()

        item = OrderItem(company_id=comp.id, order_id="ORD-1042", product_id="PROD-501", quantity=1, unit_price=100.0)
        db.add(item)

        faq = SupportFAQ(
            company_id=comp.id,
            category="general_support",
            question="What is your return policy?",
            answer="You can return items within 30 days.",
            keywords="return, refund, policy"
        )
        db.add(faq)
        db.commit()
    finally:
        db.close()

    yield

    # Clean up tables after test
    Base.metadata.drop_all(bind=engine)

client = TestClient(app)

def test_health_endpoint():
    # Health endpoint is public and requires no API key
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database_status"] == "connected"
    assert "app_name" in data

def test_missing_api_key():
    response = client.post(
        "/api/support/context",
        json={
            "category": "general_support",
            "customer_message": "Hello",
        }
    )
    assert response.status_code == 401

def test_invalid_api_key():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "wrong-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "Hello",
        }
    )
    assert response.status_code == 401

def test_valid_order_issue():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "I need help with my order.",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["category"] == "order_issue"
    assert data["context_type"] == "order_details"
    assert data["context"]["order_id"] == "ORD-1042"
    assert data["context"]["modification_possible"] is True

def test_invalid_category():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "unknown_category",
            "customer_message": "Hello",
        }
    )
    assert response.status_code == 422  # Pydantic validation error

def test_empty_customer_message():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "   ",
        }
    )
    assert response.status_code == 422

def test_missing_order_id():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Where is my order?",
            "customer_id": "CUST-1001"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert "error" in data["context"]

def test_customer_order_mismatch():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "customer_id": "CUST-9999",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert "mismatch" in data["context"]["error"].lower()

def test_product_inquiry():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "product_inquiry",
            "customer_message": "Do you have headphones?",
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context_type"] == "product_search_results"
    assert len(data["context"]["products"]) > 0
    assert data["context"]["products"][0]["name"] == "Test Headphones"

def test_refund_request():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "refund_request",
            "customer_message": "I want a refund",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context_type"] == "refund_eligibility"
    assert "refund_eligible" in data["context"]

def test_delivery_issue():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "delivery_issue",
            "customer_message": "When will it arrive?",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context_type"] == "delivery_details"
    assert data["context"]["delivery_status"] == "pending"

def test_general_support_faq():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "What is your return policy?",
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context_type"] == "faq_results"
    assert len(data["context"]["faqs"]) > 0
    assert "30 days" in data["context"]["faqs"][0]["answer"]

def test_delivery_issue_valid_estimate():
    # ORD-1042 in test fixture has future estimated_delivery and tracking_number=None (pending)
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "delivery_issue",
            "customer_message": "Where is my order?",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context_type"] == "delivery_details"
    assert data["context"]["estimated_delivery"] is not None
    assert data["context"]["estimate_expired"] is False

def test_delivery_issue_expired_estimate():
    # Modify order in DB to have expired estimated_delivery
    db = SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == "ORD-1042").first()
        order.estimated_delivery = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        order.tracking_number = "TRK-EXPIRED-123"
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "delivery_issue",
            "customer_message": "Where is my delivery?",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context"]["estimate_expired"] is True
    assert data["context"]["estimated_delivery"] is None
    assert data["requires_human_review"] is True

def test_delivery_issue_missing_tracking():
    db = SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == "ORD-1042").first()
        order.estimated_delivery = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=2)
        order.tracking_number = None  # Missing tracking
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "delivery_issue",
            "customer_message": "Tracking status please",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["context"]["tracking_number"] == "Not yet assigned"
    assert data["requires_human_review"] is True

def test_delivery_issue_ownership_mismatch():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "delivery_issue",
            "customer_message": "Where is my order?",
            "customer_id": "CUST-WRONG",
            "order_id": "ORD-1042"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert "mismatch" in data["context"]["error"].lower()
    assert data["requires_human_review"] is True

def test_cors_allowed_origin():
    response = client.options(
        "/api/support/context",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST"
        }
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"

def test_cors_disallowed_origin():
    response = client.options(
        "/api/support/context",
        headers={
            "Origin": "http://evil-site.com",
            "Access-Control-Request-Method": "POST"
        }
    )
    # Disallowed origin does not get access-control-allow-origin header
    assert response.headers.get("access-control-allow-origin") is None

def test_excessive_customer_message_length():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "a" * 2001,
        }
    )
    assert response.status_code == 422

def test_company_creation_and_unique_slug():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.slug == "test-company").first()
        assert comp is not None
        assert comp.name == "Test Company"

        duplicate_comp = Company(name="Another Company", slug="test-company", status="active")
        db.add(duplicate_comp)
        with pytest.raises(Exception):
            db.commit()
        db.rollback()
    finally:
        db.close()

def test_tenant_relationships():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.slug == "test-company").first()
        assert len(comp.customers) == 1
        assert len(comp.products) == 1
        assert len(comp.orders) == 1
        assert len(comp.support_faqs) == 1
        assert comp.customers[0].customer_id == "CUST-1001"
        assert comp.products[0].product_id == "PROD-501"
        assert comp.orders[0].order_id == "ORD-1042"
    finally:
        db.close()

def test_migration_repeatability_and_preservation():
    from seed import seed_database
    seed_database()
    # Run seed_database second time to verify repeatability (idempotency)
    seed_database()
    db = SessionLocal()
    try:
        companies = db.query(Company).filter(Company.slug == "demo-company").all()
        assert len(companies) == 1
        # Verify total products across database include seeded products
        all_products = db.query(Product).all()
        assert len(all_products) >= 3
        faqs = db.query(SupportFAQ).filter(SupportFAQ.company_id == companies[0].id).all()
        assert len(faqs) >= 5
    finally:
        db.close()

def test_sqlite_foreign_keys_enabled():
    db = SessionLocal()
    try:
        result = db.execute(text("PRAGMA foreign_keys")).scalar()
        assert result == 1, "SQLite foreign keys are not enabled!"
    finally:
        db.close()

def test_cross_company_order_item_rejected():
    db = SessionLocal()
    try:
        # Create Company B
        comp_b = Company(name="Company B", slug="company-b", status="active")
        db.add(comp_b)
        db.flush()

        # Product in Company B
        prod_b = Product(company_id=comp_b.id, product_id="PROD-B99", name="Prod B", price=50.0)
        db.add(prod_b)
        db.flush()

        # Try to add an OrderItem referencing Company A's order (ORD-1042) with Company B's product and Company A's ID
        # Due to composite foreign key constraint: foreign key mismatch or integrity error
        invalid_item = OrderItem(
            company_id=1, # Company A ID
            order_id="ORD-1042",
            product_id="PROD-B99", # Product belongs to Company B, not Company A
            quantity=1,
            unit_price=50.0
        )
        db.add(invalid_item)
        with pytest.raises(Exception):
            db.commit()
        db.rollback()
    finally:
        db.close()

def test_company_deletion_safety_soft_delete():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.slug == "test-company").first()
        assert comp is not None
        # Implement soft delete / status suspension instead of hard deletion
        comp.status = "suspended"
        db.commit()
        db.refresh(comp)
        assert comp.status == "suspended"
    finally:
        db.close()


