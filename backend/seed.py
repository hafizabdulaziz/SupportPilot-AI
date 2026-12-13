from datetime import datetime, timedelta, timezone
from app.database import engine, SessionLocal, Base
from app.models import Company, Customer, Product, Order, OrderItem, SupportFAQ

def seed_database():
    print("Initializing database tables...")
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        print("Seeding multi-company development data...")

        # 1. Default Demo Company
        demo_company = db.query(Company).filter(Company.slug == "demo-company").first()
        if not demo_company:
            demo_company = Company(
                name="Demo Support Company",
                slug="demo-company",
                status="active"
            )
            db.add(demo_company)
            db.commit()
            db.refresh(demo_company)
            print(f"Created default company: {demo_company.name} (ID: {demo_company.id})")
        else:
            print(f"Default company already exists: {demo_company.name} (ID: {demo_company.id})")

        company_id = demo_company.id

        # 2. Customers
        customers_data = [
            {"customer_id": "CUST-1001", "name": "Ali Khan"},
            {"customer_id": "CUST-1002", "name": "Ayesha Ahmed"},
        ]
        for c_data in customers_data:
            existing = db.query(Customer).filter(Customer.customer_id == c_data["customer_id"]).first()
            if not existing:
                customer = Customer(
                    company_id=company_id,
                    customer_id=c_data["customer_id"],
                    name=c_data["name"]
                )
                db.add(customer)
                print(f"Added customer: {c_data['customer_id']} for company {company_id}")
            else:
                if existing.company_id is None:
                    existing.company_id = company_id
                    db.commit()

        # 3. Products (at least 3)
        products_data = [
            {
                "product_id": "PROD-501",
                "name": "Wireless Noise-Cancelling Headphones",
                "description": "High-fidelity Bluetooth headphones with active noise cancellation and 30-hour battery life.",
                "price": 149.99,
                "currency": "USD",
                "stock_quantity": 45,
                "is_active": True,
            },
            {
                "product_id": "PROD-502",
                "name": "Ergonomic Mechanical Keyboard",
                "description": "RGB backlit mechanical keyboard with tactile brown switches and wrist rest.",
                "price": 89.99,
                "currency": "USD",
                "stock_quantity": 20,
                "is_active": True,
            },
            {
                "product_id": "PROD-503",
                "name": "Ultra-Wide 4K Gaming Monitor",
                "description": "34-inch curved IPS display with 144Hz refresh rate and HDR support.",
                "price": 499.99,
                "currency": "USD",
                "stock_quantity": 8,
                "is_active": True,
            },
        ]
        for p_data in products_data:
            existing = db.query(Product).filter(Product.product_id == p_data["product_id"]).first()
            if not existing:
                product = Product(company_id=company_id, **p_data)
                db.add(product)
                print(f"Added product: {p_data['product_id']} for company {company_id}")
            else:
                if existing.company_id is None:
                    existing.company_id = company_id
                    db.commit()

        # 4. Orders and Order Items (ORD-1042, ORD-1043, ORD-1044)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        orders_data = [
            {
                "order_id": "ORD-1042",
                "customer_id": "CUST-1001",
                "status": "processing",
                "delivery_status": "pending",
                "tracking_number": None,
                "total_amount": 149.99,
                "currency": "USD",
                "estimated_delivery": now + timedelta(days=5),
                "delivered_at": None,
                "items": [
                    {"product_id": "PROD-501", "quantity": 1, "unit_price": 149.99}
                ]
            },
            {
                "order_id": "ORD-1043",
                "customer_id": "CUST-1001",
                "status": "shipped",
                "delivery_status": "in_transit",
                "tracking_number": "TRK-987654321",
                "total_amount": 89.99,
                "currency": "USD",
                "estimated_delivery": now + timedelta(days=2),
                "delivered_at": None,
                "items": [
                    {"product_id": "PROD-502", "quantity": 1, "unit_price": 89.99}
                ]
            },
            {
                "order_id": "ORD-1044",
                "customer_id": "CUST-1002",
                "status": "delivered",
                "delivery_status": "delivered",
                "tracking_number": "TRK-123456789",
                "total_amount": 499.99,
                "currency": "USD",
                "estimated_delivery": now - timedelta(days=3),
                "delivered_at": now - timedelta(days=3),
                "items": [
                    {"product_id": "PROD-503", "quantity": 1, "unit_price": 499.99}
                ]
            },
        ]

        for o_data in orders_data:
            existing = db.query(Order).filter(Order.order_id == o_data["order_id"]).first()
            items_info = o_data.pop("items")
            if not existing:
                order = Order(company_id=company_id, **o_data)
                db.add(order)
                db.flush()
                for item_info in items_info:
                    item = OrderItem(company_id=company_id, order_id=order.order_id, **item_info)
                    db.add(item)
                print(f"Added order and items: {o_data['order_id']} for company {company_id}")
            else:
                if existing.company_id is None:
                    existing.company_id = company_id
                existing.estimated_delivery = o_data["estimated_delivery"]
                existing.status = o_data["status"]
                existing.delivery_status = o_data["delivery_status"]
                existing.tracking_number = o_data["tracking_number"]
                db.commit()
                print(f"Updated seed order delivery details: {o_data['order_id']}")

        # 5. Support FAQs
        faqs_data = [
            {
                "category": "refund_request",
                "question": "What is your refund and return policy?",
                "answer": "We offer full refunds within 30 days of delivery for eligible items in original condition. Unshipped processing orders can also be cancelled and refunded immediately.",
                "keywords": "refund, return, policy, money back, cancel"
            },
            {
                "category": "delivery_issue",
                "question": "Where is my order / how can I track my shipment?",
                "answer": "Once your order ships, you will receive a tracking number via email. You can check your delivery status using your Order ID and Customer ID in our support portal.",
                "keywords": "tracking, track, delivery, shipping, where is my order, arrive"
            },
            {
                "category": "order_issue",
                "question": "Can I modify or cancel my order after placing it?",
                "answer": "Orders can be modified or cancelled only while their status is 'processing'. Once an order status changes to 'shipped', it cannot be modified directly.",
                "keywords": "modify, change order, cancel order, edit"
            },
            {
                "category": "product_inquiry",
                "question": "Do products come with a warranty?",
                "answer": "Yes, all our hardware and electronics products come with a standard 1-year manufacturer warranty covering defects in materials and workmanship.",
                "keywords": "warranty, guarantee, repair, broken, defect"
            },
            {
                "category": "general_support",
                "question": "What payment methods do you accept?",
                "answer": "We accept major credit cards (Visa, MasterCard, American Express), PayPal, and secure digital wallet payments.",
                "keywords": "payment, credit card, paypal, pay, method"
            },
        ]

        for f_data in faqs_data:
            existing = db.query(SupportFAQ).filter(SupportFAQ.question == f_data["question"]).first()
            if not existing:
                faq = SupportFAQ(company_id=company_id, **f_data)
                db.add(faq)
                print(f"Added FAQ for company {company_id}: {f_data['question'][:30]}...")
            else:
                if existing.company_id is None:
                    existing.company_id = company_id
                    db.commit()

        db.commit()
        print("\n[SUCCESS] Database seeded successfully with multi-company data!")
    except Exception as e:
        db.rollback()
        print(f"[ERROR] Failed to seed database: {e}")
        raise e
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
