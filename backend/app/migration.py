import sqlite3
import os
import shutil
from pathlib import Path

def backup_database(db_path: str) -> str:
    """Creates a timestamped backup of the SQLite database file for rollback purposes."""
    db_file = Path(db_path)
    if not db_file.exists():
        raise FileNotFoundError(f"Database file not found at {db_path}")
    backup_path = db_file.with_suffix(db_file.suffix + ".bak")
    shutil.copy2(db_file, backup_path)
    return str(backup_path)

def rollback_database(db_path: str, backup_path: str):
    """Restores database from backup in case of migration failure."""
    if Path(backup_path).exists():
        shutil.copy2(backup_path, db_path)

def migrate_legacy_sqlite_database(db_path: str) -> bool:
    """
    Safely migrates a legacy SupportPilot-AI SQLite database to the multi-tenant architecture:
    1. Backs up database.
    2. Checks if order_items has company_id. If already present, migration is idempotent.
    3. Adds company_id to order_items and populates it from orders.company_id.
    4. Recreates tables with composite unique constraints and composite foreign keys.
    5. Enforces PRAGMA foreign_keys = ON and runs PRAGMA foreign_key_check.
    """
    db_file = Path(db_path)
    if not db_file.exists():
        raise FileNotFoundError(f"Database at {db_path} does not exist.")

    backup_path = backup_database(db_path)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # Disable foreign keys during migration structure changes
        cursor.execute("PRAGMA foreign_keys = OFF;")

        # Check if order_items table exists
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='order_items';")
        if not cursor.fetchone():
            # If order_items table doesn't exist yet, nothing to migrate
            conn.commit()
            conn.close()
            return True

        # Check if company_id column already exists in order_items
        cursor.execute("PRAGMA table_info(order_items);")
        columns = [col[1] for col in cursor.fetchall()]

        if "company_id" in columns:
            # Migration already applied (Idempotent check)
            cursor.execute("PRAGMA foreign_keys = ON;")
            conn.commit()
            conn.close()
            return True

        # 1. Add company_id column to order_items
        cursor.execute("ALTER TABLE order_items ADD COLUMN company_id INTEGER;")

        # 2. Populate company_id from parent orders table
        cursor.execute("""
            UPDATE order_items
            SET company_id = (
                SELECT orders.company_id 
                FROM orders 
                WHERE orders.order_id = order_items.order_id
            )
        """)

        # Check for any orphaned order_items where company_id is still NULL
        cursor.execute("SELECT COUNT(*) FROM order_items WHERE company_id IS NULL;")
        orphaned_count = cursor.fetchone()[0]
        if orphaned_count > 0:
            raise ValueError(f"Migration aborted: Found {orphaned_count} order_items with ambiguous or missing company ownership.")

        # 3. Recreate products, orders, and order_items with composite constraints and foreign keys in SQLite
        # SQLite doesn't support ALTER TABLE to add composite foreign keys or unique constraints directly,
        # so we perform the standard SQLite table rebuilding migration pattern.

        # --- PRODUCTS ---
        cursor.execute("ALTER TABLE products RENAME TO products_old;")
        cursor.execute("""
            CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                product_id VARCHAR NOT NULL,
                name VARCHAR NOT NULL,
                description TEXT,
                price FLOAT NOT NULL,
                currency VARCHAR DEFAULT 'USD',
                stock_quantity INTEGER DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                Datetime DATETIME,
                created_at DATETIME,
                CONSTRAINT _company_product_uc UNIQUE (company_id, product_id),
                FOREIGN KEY(company_id) REFERENCES companies (id)
            );
        """)
        cursor.execute("""
            INSERT INTO products (id, company_id, product_id, name, description, price, currency, stock_quantity, is_active, created_at)
            SELECT id, company_id, product_id, name, description, price, currency, stock_quantity, is_active, created_at
            FROM products_old;
        """)
        cursor.execute("DROP TABLE products_old;")

        # --- ORDERS ---
        cursor.execute("ALTER TABLE orders RENAME TO orders_old;")
        cursor.execute("""
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                order_id VARCHAR NOT NULL,
                customer_id VARCHAR NOT NULL,
                status VARCHAR NOT NULL,
                delivery_status VARCHAR NOT NULL,
                tracking_number VARCHAR,
                total_amount FLOAT NOT NULL,
                currency VARCHAR DEFAULT 'USD',
                estimated_delivery DATETIME,
                delivered_at DATETIME,
                created_at DATETIME,
                CONSTRAINT _company_order_uc UNIQUE (company_id, order_id),
                FOREIGN KEY(company_id) REFERENCES companies (id),
                FOREIGN KEY(customer_id) REFERENCES customers (customer_id)
            );
        """)
        # Note: checking if customers has composite primary key or index, if not standard customer_id
        # Let's check customers table structure or reference companies(id) / customers(customer_id)
        # In existing models.py, customers has customer_id as primary key or unique index.
        cursor.execute("""
            INSERT INTO orders (id, company_id, order_id, customer_id, status, delivery_status, tracking_number, total_amount, currency, estimated_delivery, delivered_at, created_at)
            SELECT id, company_id, order_id, customer_id, status, delivery_status, tracking_number, total_amount, currency, estimated_delivery, delivered_at, created_at
            FROM orders_old;
        """)
        cursor.execute("DROP TABLE orders_old;")

        # --- ORDER_ITEMS ---
        cursor.execute("ALTER TABLE order_items RENAME TO order_items_old;")
        cursor.execute("""
            CREATE TABLE order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                order_id VARCHAR NOT NULL,
                product_id VARCHAR NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price FLOAT NOT NULL,
                FOREIGN KEY(company_id) REFERENCES companies (id),
                FOREIGN KEY(company_id, order_id) REFERENCES orders (company_id, order_id),
                FOREIGN KEY(company_id, product_id) REFERENCES products (company_id, product_id)
            );
        """)
        cursor.execute("""
            INSERT INTO order_items (id, company_id, order_id, product_id, quantity, unit_price)
            SELECT id, company_id, order_id, product_id, quantity, unit_price
            FROM order_items_old;
        """)
        cursor.execute("DROP TABLE order_items_old;")

        # Re-enable foreign keys
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Run integrity check
        cursor.execute("PRAGMA foreign_key_check;")
        fk_violations = cursor.fetchall()
        if fk_violations:
            raise ValueError(f"Migration integrity check failed due to foreign key violations: {fk_violations}")

        conn.commit()
        conn.close()
        return True

    except Exception as e:
        conn.rollback()
        conn.close()
        rollback_database(db_path, backup_path)
        raise e
