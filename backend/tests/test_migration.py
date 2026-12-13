import pytest
import sqlite3
import os
from pathlib import Path
from app.migration import (
    migrate_legacy_sqlite_database,
    backup_database,
    check_migration_status,
    rollback_database
)

def create_legacy_database(db_path: str):
    """Creates a raw legacy SQLite database mimicking pre-5.3.1 schema (no company_id on order_items)."""
    if Path(db_path).exists():
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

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

def test_wal_mode_backup(tmp_path):
    """1. Test backup correctness in SQLite WAL mode."""
    db_file = tmp_path / "wal_test.db"
    create_legacy_database(str(db_file))

    # Enable WAL mode and write data
    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("INSERT INTO support_faqs (company_id, category, question, answer, keywords) VALUES (1, 'Billing', 'Q1', 'A1', 'kw');")
    conn.commit()
    conn.close()

    backup_path = backup_database(str(db_file))
    assert Path(backup_path).exists()

    # Verify backup contains WAL-committed data
    b_conn = sqlite3.connect(backup_path)
    b_cur = b_conn.cursor()
    b_cur.execute("SELECT COUNT(*) FROM support_faqs;")
    assert b_cur.fetchone()[0] == 1
    b_conn.close()

def test_backup_creation_failure(tmp_path):
    """2. Test backup creation failure when path is invalid."""
    with pytest.raises((FileNotFoundError, RuntimeError)):
        backup_database(str(tmp_path / "non_existent.db"))

def test_backup_integrity_verification(tmp_path):
    """3. Test backup integrity check mechanism."""
    db_file = tmp_path / "integrity_test.db"
    create_legacy_database(str(db_file))

    backup_path = backup_database(str(db_file))
    assert Path(backup_path).exists()

    # Corrupt backup file deliberately
    with open(backup_path, "wb") as f:
        f.write(b"corrupted sqlite file header")

    with pytest.raises(Exception):
        backup_database(str(db_file))

def test_complete_schema_detection(tmp_path):
    """4. Test complete schema detection ('completed')."""
    db_file = tmp_path / "complete_test.db"
    create_legacy_database(str(db_file))
    migrate_legacy_sqlite_database(str(db_file))

    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    status = check_migration_status(cursor)
    conn.close()
    assert status == 'completed'

def test_partial_or_interrupted_schema_detection(tmp_path):
    """5. Test partially migrated or interrupted schema detection ('partial_or_interrupted')."""
    db_file = tmp_path / "partial_test.db"
    create_legacy_database(str(db_file))

    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    # Simulate interrupted state by creating a leftover *_old table
    cursor.execute("CREATE TABLE products_old (id INT);")
    conn.commit()
    status = check_migration_status(cursor)
    conn.close()
    assert status == 'partial_or_interrupted'

def test_migration_interruption_recovery(tmp_path):
    """6. Test migration interruption recovery (automatic restore and successful resume)."""
    db_file = tmp_path / "recovery_test.db"
    create_legacy_database(str(db_file))

    # Perform initial successful migration
    assert migrate_legacy_sqlite_database(str(db_file)) is True

    # Artificially corrupt state by renaming order_items to order_items_old (simulating interruption)
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("ALTER TABLE order_items RENAME TO order_items_old;")
    conn.commit()
    conn.close()

    # Running migration should detect 'partial_or_interrupted', rollback/recover from backup, and complete successfully
    assert migrate_legacy_sqlite_database(str(db_file)) is True

    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    assert check_migration_status(cursor) == 'completed'
    conn.close()

def test_repeated_migration_idempotency(tmp_path):
    """7. Test repeated migration (idempotency)."""
    db_file = tmp_path / "idempotent_test.db"
    create_legacy_database(str(db_file))

    assert migrate_legacy_sqlite_database(str(db_file)) is True
    assert migrate_legacy_sqlite_database(str(db_file)) is True # Second run should be no-op/completed

def test_cross_company_fk_enforcement(tmp_path):
    """8. Test existing cross-company FK enforcement at SQLite level after migration."""
    db_file = tmp_path / "fk_test.db"
    create_legacy_database(str(db_file))
    migrate_legacy_sqlite_database(str(db_file))

    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    # Insert Company 2 and Product for Company 2
    cursor.execute("INSERT INTO companies (id, name, slug, status) VALUES (2, 'Corp Two', 'corp-two', 'active');")
    cursor.execute("INSERT INTO products (company_id, product_id, name, price) VALUES (2, 'PROD-2', 'Product 2', 10.0);")
    conn.commit()

    # Try inserting order item with company_id=1 referencing product from company_id=2 -> should fail
    with pytest.raises(sqlite3.IntegrityError):
        cursor.execute("""
            INSERT INTO order_items (company_id, order_id, product_id, quantity, unit_price)
            VALUES (1, 'ORD-999', 'PROD-2', 1, 10.0);
        """)
        conn.commit()
    conn.close()

def test_record_and_id_preservation(tmp_path):
    """9. Test existing record, ID, and business identifier preservation."""
    db_file = tmp_path / "preservation_test.db"
    create_legacy_database(str(db_file))
    migrate_legacy_sqlite_database(str(db_file))

    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("SELECT id, company_id, order_id, customer_id, total_amount FROM orders;")
    order = cursor.fetchone()
    assert order == (1, 1, 'ORD-999', 'CUST-999', 49.99)

    cursor.execute("SELECT id, company_id, order_id, product_id, quantity FROM order_items;")
    item = cursor.fetchone()
    assert item == (1, 1, 'ORD-999', 'PROD-999', 1)
    conn.close()

def test_rollback_behavior(tmp_path):
    """10. Test rollback behavior on unrecoverable migration failure (e.g. orphaned records)."""
    db_file = tmp_path / "rollback_test.db"
    create_legacy_database(str(db_file))

    # Introduce orphaned order item
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()
    cursor.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES ('ORD-ORPHAN', 'PROD-999', 1, 10.0);")
    conn.commit()
    conn.close()

    with pytest.raises(ValueError, match="Found 1 order_items with ambiguous or missing company ownership"):
        migrate_legacy_sqlite_database(str(db_file))

    # Verify original file exists
    assert Path(str(db_file)).exists()
