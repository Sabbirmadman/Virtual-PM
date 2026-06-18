"""SAQ workers for the Virtual PM pipeline (Agent D).

The API enqueues processing via ``from app.workers.tasks import process_source``;
it is also re-exported here for convenience.
"""
from __future__ import annotations

from app.workers.tasks import process_source

__all__ = ["process_source"]
