"""FastAPI application factory.

This wires together the REST API (app/api) and the MCP server (app/mcp). Each is imported
defensively so the app still boots if a layer is mid-build. The API layer owns app/api and
exposes `api_router`; the MCP layer owns app/mcp and exposes `mount_mcp(app)`.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings

logging.basicConfig(level=settings.log_level)
log = logging.getLogger("virtual_pm")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """On SQLite, create all tables on startup (the Alembic migration is Postgres-specific:
    it runs ``CREATE EXTENSION vector`` and emits pgvector DDL). On Postgres this is skipped —
    schema there is managed by ``alembic upgrade head``."""
    if settings.database_url.startswith("sqlite"):
        import app.db.sqlite_compat  # noqa: F401  (ensure the Vector->SQLite hook is registered)
        import app.models  # noqa: F401  (register every table on Base.metadata)
        from app.db.base import Base
        from app.db.session import engine

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        log.info("SQLite backend: ensured all tables exist.")
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Virtual PM — AI Requirements Manager",
        version="0.1.0",
        description="Core domain API + MCP server for the AI Requirements Manager.",
        lifespan=lifespan,
    )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "env": settings.app_env}

    # --- REST API (owned by app/api) ---
    try:
        from app.api import api_router

        app.include_router(api_router, prefix="/api")
    except Exception as exc:  # pragma: no cover - resilient boot during build
        log.warning("REST API not mounted yet: %s", exc)

    # --- MCP server (owned by app/mcp), mounted at /mcp ---
    try:
        from app.mcp import mount_mcp

        mount_mcp(app)
    except Exception as exc:  # pragma: no cover - resilient boot during build
        log.warning("MCP server not mounted yet: %s", exc)

    return app


app = create_app()
