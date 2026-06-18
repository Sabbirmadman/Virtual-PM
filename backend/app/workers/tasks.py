"""SAQ task functions for the ingestion / intelligence pipeline.

Each task opens its own ``SessionFactory`` session, runs the corresponding pipeline
coroutine, and commits. SAQ passes a context dict as the first positional argument;
these signatures accept ``ctx`` and accept the id as a keyword so they also work when
called directly (the inline-fallback path when SAQ/Redis is unavailable).

The ``saq`` import is guarded so this module imports even without SAQ installed —
the API only needs ``process_source`` to enqueue (or, offline, run inline).
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from app.db.session import SessionFactory
from app.pipeline import process_source as _process_source_pipeline
from app.pipeline import run_intelligence as _run_intelligence_pipeline
from app.pipeline.ingest import ingest_source as _ingest_pipeline
from app.pipeline.intelligence import rebuild_graph as _rebuild_graph_pipeline
from app.services.intelligence import (
    run_baseline_intelligence as _run_baseline_intelligence_pipeline,
)
from app.workers.queue import queue

logger = logging.getLogger(__name__)


def _as_uuid(value: str | uuid.UUID) -> uuid.UUID:
    """Coerce an id to uuid.UUID.

    SAQ serializes job kwargs to JSON, so ids arrive at the worker as plain strings; the ORM's
    UUID columns (notably on SQLite) require an actual ``uuid.UUID``. Coercing here keeps the
    in-process (UUID) and queued (str) call paths identical.
    """
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


async def _run_in_session(coro_factory) -> Any:
    """Open a session, run the coroutine factory(session), commit, return its result."""
    async with SessionFactory() as session:
        try:
            result = await coro_factory(session)
            await session.commit()
            return result
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# SAQ task functions. ctx is the SAQ job context (ignored here); ids come as kwargs.
# ---------------------------------------------------------------------------


async def ingest_source(ctx: dict | None = None, *, source_id: str | uuid.UUID) -> dict:
    sid = _as_uuid(source_id)
    chunks = await _run_in_session(lambda s: _ingest_pipeline(s, sid))
    return {"source_id": str(sid), "chunks": len(chunks or [])}


async def run_intelligence(ctx: dict | None = None, *, project_id: str | uuid.UUID) -> dict:
    pid = _as_uuid(project_id)
    await _run_in_session(lambda s: _run_intelligence_pipeline(s, pid))
    return {"project_id": str(pid), "status": "done"}


async def rebuild_graph(ctx: dict | None = None, *, project_id: str | uuid.UUID) -> dict:
    pid = _as_uuid(project_id)
    assignments = await _run_in_session(lambda s: _rebuild_graph_pipeline(s, pid))
    return {"project_id": str(pid), "clusters": len(assignments or {})}


async def run_baseline_intelligence(
    ctx: dict | None = None, *, project_id: str | uuid.UUID
) -> dict:
    """Post-approval baseline sweep: requirement-level passes over the agreed baseline.

    Enqueued by the review service after proposals are approved into Requirements. Opens its
    own session, runs every requirement-level pass (resiliently), and commits.
    """
    pid = _as_uuid(project_id)
    result = await _run_in_session(
        lambda s: _run_baseline_intelligence_pipeline(s, pid)
    )
    return result or {"project_id": str(pid), "status": "done"}


async def process_source(source_id: str | uuid.UUID, ctx: dict | None = None) -> dict:
    """Chain ingest -> extract -> intelligence for a source.

    Enqueues onto SAQ when available; otherwise runs the pipeline inline so the API
    works offline. The API imports this symbol (``from app.workers.tasks import
    process_source``) and calls it after creating a Source.

    Accepts ``source_id`` positionally (API usage) or as the SAQ ``ctx``-first form;
    both work because we sniff which argument is the context dict.
    """
    # SAQ may invoke as process_source(ctx, source_id=...) — normalize.
    if isinstance(source_id, dict) and ctx is not None:
        source_id, ctx = ctx, source_id  # type: ignore[assignment]

    sid = _as_uuid(source_id)
    if queue is not None:
        try:
            # A full process_source runs extraction + 6 intelligence passes, each making real
            # LLM calls — well beyond SAQ's 10s default job timeout. Give it a generous ceiling.
            await queue.enqueue("process_source_job", source_id=str(sid), timeout=600, retries=1)
            return {"source_id": str(sid), "enqueued": True}
        except Exception as exc:  # pragma: no cover - depends on redis
            logger.warning("enqueue failed (%s); running inline", exc)

    await _run_in_session(lambda s: _process_source_pipeline(s, sid))
    return {"source_id": str(sid), "enqueued": False}


async def process_source_job(ctx: dict | None = None, *, source_id: str | uuid.UUID) -> dict:
    """The actual SAQ-side worker body for a queued process_source (avoids re-enqueue)."""
    sid = _as_uuid(source_id)
    await _run_in_session(lambda s: _process_source_pipeline(s, sid))
    return {"source_id": str(sid), "status": "done"}


def run_sync(coro):
    """Helper for non-async callers (e.g. scripts) to drive a task coroutine."""
    return asyncio.run(coro)


__all__ = [
    "ingest_source",
    "run_intelligence",
    "run_baseline_intelligence",
    "rebuild_graph",
    "process_source",
    "process_source_job",
    "run_sync",
]
