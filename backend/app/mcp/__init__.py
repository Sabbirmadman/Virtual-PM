"""MCP server package for Virtual PM (Agent E).

Exposes :func:`mount_mcp` which mounts the FastMCP server (Streamable-HTTP transport)
onto the FastAPI app at ``/mcp``. Everything here is import-safe: if the ``mcp`` SDK is
not installed (or the mounting API differs), ``mount_mcp`` degrades to a logged no-op so
the FastAPI app still boots.

CONTRACT-NOTE: the FastMCP Streamable-HTTP ASGI app carries its own Starlette lifespan
(it starts the session manager). Mounting a sub-app does NOT run its lifespan unless the
parent app's lifespan delegates to it, so :func:`mount_mcp` wires the FastMCP session
manager into the parent FastAPI app's router lifespan when possible.
"""
from __future__ import annotations

import contextlib
import logging

from fastapi import FastAPI

logger = logging.getLogger("virtual_pm.mcp")


def mount_mcp(app: FastAPI) -> None:
    """Mount the FastMCP Streamable-HTTP app at ``/mcp`` on ``app``.

    Import-safe and defensive: any failure (missing SDK, API drift) is logged and the
    function returns without raising, so the FastAPI app continues to boot.
    """
    try:
        from app.mcp.server import mcp
    except Exception as exc:  # noqa: BLE001 - degrade gracefully if SDK/server unavailable
        logger.warning("MCP server unavailable; /mcp not mounted: %s", exc)
        return

    # Build the Streamable-HTTP ASGI sub-app. The SDK exposes `streamable_http_app()`
    # in current `mcp` versions; fall back to `sse_app()` only if that is absent.
    sub_app = None
    for builder_name in ("streamable_http_app", "sse_app"):
        builder = getattr(mcp, builder_name, None)
        if builder is None:
            continue
        try:
            sub_app = builder()
            logger.info("MCP: using FastMCP.%s() for the /mcp ASGI app", builder_name)
            break
        except Exception as exc:  # noqa: BLE001
            logger.warning("MCP: %s() failed (%s); trying next approach", builder_name, exc)

    if sub_app is None:
        logger.warning("MCP: no usable FastMCP ASGI app builder found; /mcp not mounted")
        return

    # Wire the FastMCP session manager into the parent app's lifespan so the
    # Streamable-HTTP transport is actually started/stopped. Without this, a mounted
    # sub-app's lifespan would not run under Starlette's default mounting.
    session_manager = getattr(mcp, "session_manager", None)
    if session_manager is not None and getattr(session_manager, "run", None) is not None:
        _attach_lifespan(app, session_manager)

    try:
        app.mount("/mcp", sub_app)
        logger.info("MCP server mounted at /mcp")
    except Exception as exc:  # noqa: BLE001
        logger.warning("MCP: failed to mount sub-app at /mcp: %s", exc)


def _attach_lifespan(app: FastAPI, session_manager) -> None:
    """Chain the FastMCP session manager into ``app``'s router lifespan."""
    router = app.router
    previous = router.lifespan_context

    @contextlib.asynccontextmanager
    async def _lifespan(app_):
        async with session_manager.run():
            if previous is not None:
                async with previous(app_):
                    yield
            else:
                yield

    router.lifespan_context = _lifespan


__all__ = ["mount_mcp"]
