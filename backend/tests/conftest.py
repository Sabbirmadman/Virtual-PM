"""Shared pytest fixtures.

Provides an async SQLite (aiosqlite) engine + session so the domain layer can be tested
without a live Postgres/pgvector. The models use ``pgvector.sqlalchemy.Vector`` columns; SQLite
has no such type, so we register a SQLite compilation for it (it compiles to plain JSON/TEXT and
behaves as a no-op store) *before* the models' tables are created. That keeps
``Base.metadata.create_all`` working on SQLite while leaving the real Postgres DDL untouched.
"""
from __future__ import annotations

import pytest_asyncio
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# --- Make pgvector's Vector type compile on SQLite (no-op JSON storage for tests) ---
try:
    from pgvector.sqlalchemy import Vector

    @compiles(Vector, "sqlite")
    def _compile_vector_sqlite(element, compiler, **kw):  # pragma: no cover - DDL hook
        # On SQLite there is no vector type; store as JSON/TEXT. The pipeline never runs
        # vector ops in these tests, so this is purely to let table creation succeed.
        return "JSON"
except Exception:  # pragma: no cover - pgvector not installed
    Vector = None  # type: ignore


# Import models AFTER registering the Vector compilation so metadata is complete and creatable.
from app.db.base import Base  # noqa: E402
import app.models  # noqa: E402,F401  (registers every table on Base.metadata)

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture
async def engine():
    """A fresh in-memory SQLite engine with all tables created, torn down after each test."""
    eng = create_async_engine(TEST_DATABASE_URL, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield eng
    finally:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await eng.dispose()


@pytest_asyncio.fixture
async def session(engine):
    """An async session bound to the per-test SQLite engine."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s
