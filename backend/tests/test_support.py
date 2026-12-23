import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from app.database import engine, SessionLocal, Base
from app.main import app
from app.config import settings
from app.models import Customer, Product, Order, OrderItem, SupportFAQ, Company
from db_utils import drop_test_database, is_postgres_test_mode, reset_test_database

@pytest.fixture(autouse=True)
def test_setup():
    # Set a test API key for authentication tests
    settings.api_key = "test-secret-key"

    # Create tables on the isolated test engine (guarded: refuses app DBs)
    reset_test_database(engine, Base)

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

    # Clean up tables after test (guarded: refuses app DBs)
    drop_test_database(engine, Base)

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

@pytest.mark.skipif(
    is_postgres_test_mode(), reason="SQLite-specific PRAGMA foreign_keys check"
)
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

def test_support_context_rejects_ambiguous_order_identifier_across_tenants():
    db = SessionLocal()
    try:
        other = Company(name="Other Tenant", slug="other-tenant", status="active")
        db.add(other)
        db.flush()
        db.add(
            Customer(
                company_id=other.id,
                customer_id="CUST-OTHER",
                name="Other Customer",
            )
        )
        db.flush()
        db.add(
            Order(
                company_id=other.id,
                order_id="ORD-1042",  # same per-company id as the fixture order
                customer_id="CUST-OTHER",
                status="processing",
                delivery_status="pending",
                total_amount=10.0,
                currency="USD",
            )
        )
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "order_id": "ORD-1042",
        },
    )
    assert response.status_code == 400
    assert "ambiguous" in response.json()["detail"].lower()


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

def test_multi_tenant_isolation_company_a_and_b():
    db = SessionLocal()
    try:
        # Create Company A and Company B
        comp_a = Company(name="Tenant Alpha", slug="alpha", status="active")
        comp_b = Company(name="Tenant Beta", slug="beta", status="active")
        db.add_all([comp_a, comp_b])
        db.flush()

        # Company A data
        cust_a = Customer(company_id=comp_a.id, customer_id="CUST-ALPHA", name="Alpha Customer")
        prod_a = Product(company_id=comp_a.id, product_id="PROD-ALPHA", name="Alpha Widget", price=10.0, currency="USD", stock_quantity=5, is_active=True)
        order_a = Order(company_id=comp_a.id, order_id="ORD-ALPHA", customer_id="CUST-ALPHA", status="processing", delivery_status="pending", total_amount=10.0, currency="USD")
        faq_a = SupportFAQ(company_id=comp_a.id, category="general_support", question="Alpha policy?", answer="Alpha answer", keywords="alpha")

        # Company B data
        cust_b = Customer(company_id=comp_b.id, customer_id="CUST-BETA", name="Beta Customer")
        prod_b = Product(company_id=comp_b.id, product_id="PROD-BETA", name="Beta Gadget", price=20.0, currency="USD", stock_quantity=5, is_active=True)
        order_b = Order(company_id=comp_b.id, order_id="ORD-BETA", customer_id="CUST-BETA", status="processing", delivery_status="pending", total_amount=20.0, currency="USD")
        faq_b = SupportFAQ(company_id=comp_b.id, category="general_support", question="Beta policy?", answer="Beta answer", keywords="beta")

        db.add_all([cust_a, prod_a, order_a, faq_a, cust_b, prod_b, order_b, faq_b])
        db.commit()
    finally:
        db.close()

    # 1. Company A accesses its own order
    resp_a = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "customer_id": "CUST-ALPHA",
            "order_id": "ORD-ALPHA"
        }
    )
    assert resp_a.status_code == 200
    data_a = resp_a.json()
    assert data_a["success"] is True
    assert data_a["context"]["order_id"] == "ORD-ALPHA"

    # 2. Company B accesses its own order
    resp_b = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "customer_id": "CUST-BETA",
            "order_id": "ORD-BETA"
        }
    )
    assert resp_b.status_code == 200
    data_b = resp_b.json()
    assert data_b["success"] is True
    assert data_b["context"]["order_id"] == "ORD-BETA"

    # 3. Cross-tenant attempt: Company A tries to access Company B's order (ORD-BETA) with CUST-ALPHA
    resp_cross = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check order",
            "customer_id": "CUST-ALPHA",
            "order_id": "ORD-BETA"
        }
    )
    assert resp_cross.status_code == 400
    assert "different companies" in resp_cross.json()["detail"].lower()

    # 4. Product inquiry isolation: Alpha product search should not return Beta products
    resp_prod_a = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "product_inquiry",
            "customer_message": "Beta Gadget",
            "customer_id": "CUST-ALPHA",
        }
    )
    assert resp_prod_a.status_code == 200
    products_a = resp_prod_a.json()["context"]["products"]
    # Should not find Beta Gadget when scoped to Alpha customer/order context
    assert not any(p["product_id"] == "PROD-BETA" for p in products_a)


def _add_second_tenant_with_secret_product():
    db = SessionLocal()
    try:
        company = Company(name="Other Tenant", slug="other-tenant", status="active")
        db.add(company)
        db.flush()
        db.add(
            Product(
                company_id=company.id,
                product_id="PROD-OTHER-SECRET",
                name="Other Tenant Secret Widget",
                price=1.0,
                currency="USD",
                stock_quantity=1,
                is_active=True,
            )
        )
        db.commit()
    finally:
        db.close()


def test_unknown_order_identifier_does_not_fall_back_to_first_company():
    _add_second_tenant_with_secret_product()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Where is my order?",
            "order_id": "ORD-DOES-NOT-EXIST",
        },
    )

    assert response.status_code == 400
    assert "unknown customer or order identifier" in response.json()["detail"].lower()
    assert "PROD-OTHER-SECRET" not in response.text


def test_unknown_customer_identifier_does_not_expose_tenant_data():
    _add_second_tenant_with_secret_product()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "product_inquiry",
            "customer_message": "Do you have the secret widget?",
            "customer_id": "CUST-DOES-NOT-EXIST",
        },
    )

    assert response.status_code == 400
    assert "PROD-OTHER-SECRET" not in response.text
    assert "Other Tenant Secret Widget" not in response.text


def test_ambiguous_company_context_without_identifier_rejected():
    _add_second_tenant_with_secret_product()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "What is your return policy?",
        },
    )

    assert response.status_code == 400
    assert "company context required" in response.json()["detail"].lower()


def test_explicit_company_context_must_match_owned_records():
    db = SessionLocal()
    try:
        company_a = db.query(Company).filter(Company.slug == "test-company").one()
        company_b = Company(name="Context Company B", slug="context-company-b", status="active")
        db.add(company_b)
        db.commit()
        db.refresh(company_b)
        a_id, b_id = company_a.id, company_b.id
    finally:
        db.close()

    mismatch = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042",
            "company_id": b_id,
        },
    )
    assert mismatch.status_code == 400
    assert "company context mismatch" in mismatch.json()["detail"].lower()

    matching = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "order_issue",
            "customer_message": "Check my order",
            "customer_id": "CUST-1001",
            "order_id": "ORD-1042",
            "company_id": a_id,
        },
    )
    assert matching.status_code == 200
    assert matching.json()["context"]["order_id"] == "ORD-1042"


def test_explicit_company_context_scopes_lookup_without_identifier():
    db = SessionLocal()
    try:
        company_b = Company(name="Scoped Company B", slug="scoped-company-b", status="active")
        db.add(company_b)
        db.flush()
        db.add(
            SupportFAQ(
                company_id=company_b.id,
                category="general_support",
                question="Beta return policy?",
                answer="Beta-only-answer",
                keywords="return, policy",
            )
        )
        db.commit()
        b_id = company_b.id
    finally:
        db.close()

    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "What is the return policy?",
            "company_id": b_id,
        },
    )
    assert response.status_code == 200
    answers = [faq["answer"] for faq in response.json()["context"]["faqs"]]
    assert "Beta-only-answer" in answers
    assert all("30 days" not in answer for answer in answers)


def test_unknown_explicit_company_context_rejected():
    response = client.post(
        "/api/support/context",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "category": "general_support",
            "customer_message": "Hello",
            "company_id": 999999,
        },
    )
    assert response.status_code == 400
    assert "unknown or inactive company" in response.json()["detail"].lower()



