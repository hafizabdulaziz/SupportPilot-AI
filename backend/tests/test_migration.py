import pytest
import sqlite3
import os
from pathlib import Path
from app.migration import migrate_legacy_sqlite_database

def create_legacy_database(db_path: str):
    """Creates a raw legacy SQLite database mimicking pre-5.3.1 schema (no company_id on order_items)."""
    if Path(db_path).exists():
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Create legacy schema tables
    cursor.execute("""
        CREATE TABLE companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR NOT NULL,
            slug VARCHAR UNIQUE NOT NULL,
            status VARCHAR NOT NULL,
            created_at DATETIME,
            updated_at DATETIME
        );
    """)

    cursor.execute("""
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            customer_id VARCHAR UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            email VARCHAR,
            phone VARCHAR,
            created_at DATETIME,
            FOREIGN KEY(company_id) REFERENCES companies (id)
        );
    """)

    cursor.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            product_id VARCHAR UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            description TEXT,
            price FLOAT NOT NULL,
            currency VARCHAR DEFAULT 'USD',
            stock_quantity INTEGER DEFAULT 0,
            is_active BOOLEAN DEFAULT 1,
            created_at DATETIME,
            FOREIGN KEY(company_id) REFERENCES companies (id)
        );
    """)

    cursor.execute("""
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            order_id VARCHAR UNIQUE NOT NULL,
            customer_id VARCHAR NOT NULL,
            status VARCHAR NOT NULL,
            delivery_status VARCHAR NOT NULL,
            tracking_number VARCHAR,
            total_amount FLOAT NOT NULL,
            currency VARCHAR DEFAULT 'USD',
            estimated_delivery DATETIME,
            delivered_at DATETIME,
            created_at DATETIME,
            FOREIGN KEY(company_id) REFERENCES companies (id),
            FOREIGN KEY(customer_id) REFERENCES customers (customer_id)
        );
    """)

    # Legacy order_items table WITHOUT company_id column
    cursor.execute("""
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id VARCHAR NOT NULL,
            product_id VARCHAR NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price FLOAT NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders (order_id),
            FOREIGN KEY(product_id) REFERENCES products (product_id)
        );
    """)

    cursor.execute("""
        CREATE TABLE support_faqs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            category VARCHAR NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            keywords TEXT,
            created_at DATETIME,
            FOREIGN KEY(company_id) REFERENCES companies (id)
        );
    """)

    # Insert sample legacy records
    cursor.execute("INSERT INTO companies (id, name, slug, status) VALUES (1, 'Legacy Corp', 'legacy-corp', 'active');")
    cursor.execute("INSERT INTO customers (id, company_id, customer_id, name) VALUES (1, 1, 'CUST-999', 'John Legacy');")
    cursor.execute("INSERT INTO products (id, company_id, product_id, name, price) VALUES (1, 1, 'PROD-999', 'Legacy Widget', 49.99);")
    cursor.execute("INSERT INTO orders (id, company_id, order_id, customer_id, status, delivery_status, total_amount) VALUES (1, 1, 'ORD-999', 'CUST-999', 'processing', 'pending', 49.99);")
    cursor.execute("INSERT INTO order_items (id, order_id, product_id, quantity, unit_price) VALUES (1, 'ORD-999', 'PROD-999', 1, 49.99);")

    conn.commit()
    conn.close()

def test_legacy_database_migration_success(tmp_path):
    db_file = tmp_path / "legacy_test.db"
    create_legacy_database(str(db_file))

    # Run migration
    success = migrate_legacy_sqlite_database(str(db_file))
    assert success is True

    # Inspect migrated database
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()

    # 1. Verify company_id column exists in order_items
    cursor.execute("PRAGMA table_info(order_items);")
    columns = [col[1] for col in cursor.fetchall()]
    assert "company_id" in columns

    # 2. Verify company_id is populated correctly
    cursor.execute("SELECT company_id, order_id, product_id FROM order_items;")
    row = cursor.fetchone()
    assert row is not None
    assert row[0] == 1  # company_id populated from order
    assert row[1] == 'ORD-999'
    assert row[2] == 'PROD-999'

    # 3. Verify foreign keys can be enabled and enforced
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA foreign_keys;")
    assert cursor.fetchone()[0] == 1

    # 4. Verify cross-company order item insertion is rejected
    # Create Company B and Product B
    cursor.execute("INSERT INTO companies (id, name, slug, status) VALUES (2, 'Other Corp', 'other-corp', 'active');")
    cursor.execute("INSERT INTO products (id, company_id, product_id, name, price) VALUES (2, 2, 'PROD-OTHER', 'Other Widget', 10.00);")
    conn.commit()

    # Try inserting order item with company_id=1 (Legacy Corp) referencing product from company_id=2 (Other Corp)
    with pytest.raises(sqlite3.IntegrityError):
        cursor.execute("""
            INSERT INTO order_items (company_id, order_id, product_id, quantity, unit_price)
            VALUES (1, 'ORD-999', 'PROD-OTHER', 1, 10.00);
        """)
        conn.commit()

    conn.close()

def test_migration_idempotency(tmp_path):
    db_file = tmp_path / "idempotent_test.db"
    create_legacy_database(str(db_file))

    # Run migration first time
    assert migrate_legacy_sqlite_database(str(db_file)) is True

    # Run migration second time (should be idempotent and return True without error)
    assert migrate_legacy_sqlite_database(str(db_file)) is True

def test_migration_failure_rollback(tmp_path):
    db_file = tmp_path / "rollback_test.db"
    create_legacy_database(str(db_file))

    # Introduce an orphaned order_item (order_id that does not exist in orders table)
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES ('ORD-ORPHAN', 'PROD-999', 1, 10.0);")
    conn.commit()
    conn.close()

    # Migration should fail due to orphaned order_item and rollback/restore backup
    with pytest.raises(ValueError, match="Found 1 order_items with ambiguous or missing company ownership"):
        migrate_legacy_sqlite_database(str(db_file))

    # Verify database was restored from backup or handled safely
    assert Path(str(db_file)).exists()
