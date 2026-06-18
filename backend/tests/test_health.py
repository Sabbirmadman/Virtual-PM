"""Smoke test: the FastAPI app boots and /health responds 200.

Uses httpx ASGITransport so no network/server is needed. The app mounts the REST API and MCP
defensively, so this passes even while those layers are mid-build.
"""
from __future__ import annotations

import pytest

httpx = pytest.importorskip("httpx")


async def test_health_ok():
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
