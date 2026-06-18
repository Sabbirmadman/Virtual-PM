"""Async SQLAlchemy engine + session factory + FastAPI dependency."""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.db import sqlite_compat  # noqa: F401  (registers the Vector->SQLite DDL hook)

_IS_SQLITE = settings.database_url.startswith("sqlite")

_engine_kwargs: dict = {
    "echo": False,
    # pool_pre_ping is unnecessary (and unsupported as-is) for SQLite.
    "pool_pre_ping": not _IS_SQLITE,
}
if _IS_SQLITE:
    # SQLite is a dev/test backend here, shared between the API and the SAQ worker over a file in
    # WAL mode. A persistent connection pool can hand back a connection whose read transaction
    # holds a stale WAL snapshot, so a row committed by one request/process is intermittently
    # invisible to the next read. NullPool opens a fresh connection per use, which always sees the
    # latest committed WAL state. (Postgres keeps the normal pooled engine.)
    from sqlalchemy.pool import NullPool

    _engine_kwargs["poolclass"] = NullPool

engine = create_async_engine(settings.database_url, **_engine_kwargs)

if _IS_SQLITE:
    # WAL + a busy timeout let the API and the SAQ worker share one SQLite file with far less
    # lock contention; foreign_keys=ON enforces FK constraints (off by default on SQLite).
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - connection hook
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a transactional session."""
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
