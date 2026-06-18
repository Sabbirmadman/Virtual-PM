"""SAQ queue + worker settings.

SAQ is the chosen async job queue (Redis-backed). The ``saq`` import is guarded so
this module imports even when SAQ isn't installed — in that case ``queue`` is None
and the task layer falls back to running coroutines inline (see ``tasks.py``).
"""
from __future__ import annotations

import logging

from app.core.config import settings as app_settings

logger = logging.getLogger(__name__)

try:  # optional dependency
    from saq import Queue  # type: ignore

    SAQ_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only without saq installed
    Queue = None  # type: ignore
    SAQ_AVAILABLE = False


def create_queue():
    """Build the SAQ Queue from the Redis URL, or return None if SAQ is unavailable."""
    if not SAQ_AVAILABLE:
        logger.info("SAQ not installed; queue disabled (tasks run inline).")
        return None
    try:
        return Queue.from_url(app_settings.redis_url, name="virtual_pm")
    except Exception as exc:  # pragma: no cover - depends on redis availability
        logger.warning("Could not create SAQ queue: %s", exc)
        return None


# Module-level queue handle (None when SAQ/Redis is unavailable).
queue = create_queue()


# SAQ worker settings dict. Imported by ``saq app.workers.queue.settings`` to run a
# worker. Functions are registered here from tasks.py to avoid a circular import at
# module load (populated lazily by get_settings()).
def get_settings() -> dict:
    """Return the SAQ worker settings dict (queue + registered task functions)."""
    from app.workers.tasks import (
        ingest_source,
        process_source_job,
        rebuild_graph,
        run_baseline_intelligence,
        run_intelligence,
    )

    return {
        "queue": queue,
        # process_source_job is the worker-side body for queued process_source calls
        # (process_source itself enqueues, so registering it would re-enqueue).
        "functions": [
            ingest_source,
            run_intelligence,
            run_baseline_intelligence,
            rebuild_graph,
            process_source_job,
        ],
        "concurrency": 4,
    }


# SAQ resolves ``app.workers.queue.settings`` and accepts a callable returning the settings
# dict — so we expose ``get_settings`` under that name. (It must NOT be the app config object;
# that import is aliased to ``app_settings`` above to avoid shadowing this SAQ entry point.)
settings = get_settings

# Back-compat alias for any caller importing the prebuilt dict directly.
try:
    settings_dict = get_settings() if SAQ_AVAILABLE and queue is not None else {}
except Exception:  # pragma: no cover
    settings_dict = {}
