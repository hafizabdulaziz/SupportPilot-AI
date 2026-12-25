import os
import sqlite3
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.engine import Engine
from app.config import settings

# Centralized database URL from settings (supports environment variables with SQLite default)
def normalize_database_url(url: str) -> str:
    """Select the installed psycopg2 driver for generic PostgreSQL URLs.

    SQLAlchemy 2.1 resolves ``postgresql://`` to the psycopg (v3) DBAPI, but
    this project ships ``psycopg2-binary``. Managed providers such as Neon
    inject generic ``postgresql://`` URLs, so normalize them explicitly while
    leaving any URL that already names a driver untouched.
    """
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


SQLALCHEMY_DATABASE_URL = normalize_database_url(settings.database_url)

# Conditionally apply check_same_thread only for SQLite databases
_is_sqlite = SQLALCHEMY_DATABASE_URL.startswith("sqlite")
connect_args = {"check_same_thread": False} if _is_sqlite else {}
engine_options = {"connect_args": connect_args}
if not _is_sqlite:
    # Serverless/external PostgreSQL connections can be dropped while idle.
    engine_options.update(pool_pre_ping=True, pool_recycle=300)

engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_options)

# SQLite foreign key enforcement. The listener is attached to every Engine, so
# it must check the *actual* connection's dialect (not the process-wide
# DATABASE_URL) to stay a no-op for PostgreSQL/MySQL connections.
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
