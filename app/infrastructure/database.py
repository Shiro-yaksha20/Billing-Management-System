"""Database session management."""

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ..constants import DATABASE_URL
from ..models import Base

engine = create_engine(
    DATABASE_URL,
    # SQLite + StaticPool keeps one shared in-memory/file connection for app lifetime.
    # With check_same_thread=False this supports cross-thread access, but session scoping
    # remains mandatory to avoid thread contention.
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
# expire_on_commit=False intentionally keeps ORM objects usable after commit in UI flows.
# Callers should reload entities when strict fresh state is required.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Initialize the database and create tables."""
    Base.metadata.create_all(bind=engine)


# Columns added after the first release: create_all() never changes a table that exists.
ADDED_COLUMNS = (
    ("bill", "transaction_id", "VARCHAR"),
    ("bill", "payment_status", "VARCHAR"),
    ("service", "category", "VARCHAR"),
    ("service", "variant", "VARCHAR"),
    ("service", "display_name", "VARCHAR"),
    ("service", "notes", "TEXT"),
    ("service", "sac_code", "VARCHAR"),
    ("service", "package_visits", "INTEGER"),
    ("service", "package_service_id", "INTEGER"),
    ("service", "package_days", "INTEGER"),
    ("staff", "commission_percent", "NUMERIC(5, 2)"),
    ("bill", "paid_at", "DATETIME"),
    ("bill", "commission_percent", "NUMERIC(5, 2)"),
    ("bill_item", "customer_package_id", "INTEGER"),
)


def upgrade_db() -> None:
    """Bring a database made by an older version up to date."""
    with engine.begin() as connection:
        for table, column, kind in ADDED_COLUMNS:
            columns = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")}
            if columns and column not in columns:
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


@contextmanager
def db_session():
    """Provide a transactional scope around operations."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
