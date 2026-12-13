import sqlite3
import os
import shutil
from pathlib import Path

def backup_database(db_path: str) -> str:
    """
    Creates a reliable, consistent snapshot of the SQLite database using SQLite's backup API.
    Handles WAL mode and active connections, then verifies backup integrity.
    """
    db_file = Path(db_path)
    if not db_file.exists():
        raise FileNotFoundError(f"Database file not found at {db_path}")
    backup_path = db_file.with_suffix(db_file.suffix + ".bak")
    
    src_conn = None
    dest_conn = None
    try:
        src_conn = sqlite3.connect(db_path)
        dest_conn = sqlite3.connect(str(backup_path))
        with dest_conn:
            src_conn.backup(dest_conn)
        src_conn.close()
        dest_conn.close()
        src_conn = None
        dest_conn = None

        # Verify backup integrity
        verify_conn = sqlite3.connect(str(backup_path))
        verify_cursor = verify_conn.cursor()
        verify_cursor.execute("PRAGMA integrity_check;")
        res = verify_cursor.fetchone()
        verify_conn.close()

        if not res or res[0] != "ok":
            if backup_path.exists():
                backup_path.unlink()
            raise ValueError(f"Backup integrity check failed: {res}")

    except Exception as e:
        if src_conn:
            try:
                src_conn.close()
            except:
                pass
        if dest_conn:
            try:
                dest_conn.close()
            except:
                pass
        if backup_path.exists():
            try:
                backup_path.unlink()
            except:
                pass
        raise RuntimeError(f"Failed to create consistent SQLite backup: {e}") from e

    return str(backup_path)

def rollback_database(db_path: str, backup_path: str):
    """Restores database from backup in case of migration failure."""
    if backup_path and Path(backup_path).exists():
        shutil.copy2(backup_path, db_path)

def check_migration_status(cursor) -> str:
    """
    Inspects database schema and migration metadata to determine migration status:
    - 'not_started': Legacy schema without company_id on order_items.
    - 'completed': Target multi-tenant schema fully migrated and verified.
    - 'partial_or_interrupted': Inconsistent state (e.g. leftover *_old tables or missing constraints).
    """
    # Check if schema_migrations table exists and has record
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations';")
    has_meta = cursor.fetchone() is not None

    if has_meta:
        cursor.execute("SELECT migration_id FROM schema_migrations WHERE migration_id = 'v5.3.2_multi_tenant_migration';")
        if cursor.fetchone():
            return 'completed'

    # Check order_items columns
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='order_items';")
    if not cursor.fetchone():
        return 'not_started'

    cursor.execute("PRAGMA table_info(order_items);")
    columns = [col[1] for col in cursor.fetchall()]

    # Check for leftover *_old tables indicating interrupted migration
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%_old';")
    leftover_old = cursor.fetchall()

    if leftover_old:
        return 'partial_or_interrupted'

    if "company_id" not in columns:
        return 'not_started'
    else:
        # Has company_id column, check if composite foreign keys exist
        cursor.execute("PRAGMA foreign_key_list(order_items);")
        fks = cursor.fetchall()
        has_composite_fk = any(fk[2] == 'orders' and fk[3] == 'company_id' for fk in fks) and \
                           any(fk[2] == 'products' and fk[3] == 'company_id' for fk in fks)
        if has_composite_fk:
            return 'completed'
        else:
            return 'partial_or_interrupted'

def migrate_legacy_sqlite_database(db_path: str) -> bool:
    """
    Safely migrates a legacy SupportPilot-AI SQLite database to the multi-tenant architecture with hardening:
    1. Consistent SQLite backup creation & integrity check.
    2. Robust migration status detection (complete, not_started, partial_or_interrupted).
    3. Interrupted migration recovery (restoring from backup if partial/interrupted).
    4. Table rebuilding with composite unique constraints and foreign keys.
    5. Schema migration tracking table (schema_migrations).
    6. PRAGMA foreign_key_check validation.
    """
    db_file = Path(db_path)
    if not db_file.exists():
        raise FileNotFoundError(f"Database at {db_path} does not exist.")

    backup_path = backup_database(db_path)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        status = check_migration_status(cursor)

        if status == 'completed':
            conn.close()
            return True

        if status == 'partial_or_interrupted':
            # Interrupted migration detected. Rollback from backup and restart clean.
            conn.close()
            rollback_database(db_path, backup_path)
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            status = check_migration_status(cursor)
            if status == 'partial_or_interrupted':
                raise RuntimeError("Migration recovery failed: Database remains in partial/interrupted state after backup restoration.")

        if status == 'not_started':
            cursor.execute("PRAGMA foreign_keys = OFF;")

            # Ensure schema_migrations table exists
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    migration_id VARCHAR PRIMARY KEY,
                    applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # 1. Add company_id column to order_items if not present
            cursor.execute("PRAGMA table_info(order_items);")
            columns = [col[1] for col in cursor.fetchall()]
            if "company_id" not in columns:
                cursor.execute("ALTER TABLE order_items ADD COLUMN company_id INTEGER;")

            # 2. Populate company_id from parent orders table
            cursor.execute("""
                UPDATE order_items
                SET company_id = (
                    SELECT orders.company_id 
                    FROM orders 
                    WHERE orders.order_id = order_items.order_id
                )
                WHERE company_id IS NULL;
            """)

            # Check for orphaned order_items
            cursor.execute("SELECT COUNT(*) FROM order_items WHERE company_id IS NULL;")
            orphaned_count = cursor.fetchone()[0]
            if orphaned_count > 0:
                raise ValueError(f"Migration aborted: Found {orphaned_count} order_items with ambiguous or missing company ownership.")

            # 3. Recreate products, orders, and order_items with composite constraints and foreign keys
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

            # Record successful migration in tracking table
            cursor.execute("""
                INSERT OR IGNORE INTO schema_migrations (migration_id)
                VALUES ('v5.3.2_multi_tenant_migration');
            """)

            cursor.execute("PRAGMA foreign_keys = ON;")

            # Run integrity check
            cursor.execute("PRAGMA foreign_key_check;")
            fk_violations = cursor.fetchall()
            if fk_violations:
                raise ValueError(f"Migration integrity check failed due to foreign key violations: {fk_violations}")

            conn.commit()
            conn.close()
            return True

        conn.close()
        return True

    except Exception as e:
        if conn:
            try:
                conn.rollback()
                conn.close()
            except:
                pass
        rollback_database(db_path, backup_path)
        raise e
