"""Async engine/session factory. Falls back to local SQLite when DATABASE_URL is unset."""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.db.tables import Base

DEFAULT_URL = "sqlite+aiosqlite:///./bharatvoyage.db"


def make_engine(url: str = "") -> AsyncEngine:
    """Create an async engine for ``url`` (sqlite fallback)."""
    return create_async_engine(url or DEFAULT_URL, future=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory bound to ``engine``."""
    return async_sessionmaker(engine, expire_on_commit=False)


# Columns added after the first release: (table, column, DDL type, default clause). Applied idempotently on startup so an
# existing database keeps working; Alembic revision 0002 does the same for managed migrations.
LATE_COLUMNS = [
    ("itineraries", "archived", "BOOLEAN NOT NULL", "DEFAULT {false}"),
    ("itineraries", "archived_at", "TIMESTAMP WITH TIME ZONE", ""),
    ("trips", "approved_version", "INTEGER", ""),
    ("trips", "approved_at", "TIMESTAMP WITH TIME ZONE", ""),
    ("trips", "booking", "{json}", ""),
]


def _ensure_columns(sync_conn) -> None:
    insp = inspect(sync_conn)
    pg = sync_conn.dialect.name == "postgresql"
    for table, col, ddl, default in LATE_COLUMNS:
        if col in {c["name"] for c in insp.get_columns(table)}:
            continue
        ddl = ddl.replace("{json}", "JSONB" if pg else "JSON")
        default = default.replace("{false}", "false" if pg else "0")
        sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl} {default}".strip()))


async def create_all(engine: AsyncEngine) -> None:
    """Create tables (tests and sqlite dev) and add any late columns to an existing database."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
