"""Business-logic services for the Virtual PM API.

Routers stay thin; all DB access + domain logic lives here. Each function is tenant-scoped by
``project_id``. ``progress`` is framework-free so the MCP layer can reuse it directly.
"""
from __future__ import annotations

from app.services import (
    components,
    conflicts,
    graph,
    progress,
    projects,
    questions,
    requirements,
    review,
    sources,
)

__all__ = [
    "projects",
    "sources",
    "requirements",
    "review",
    "conflicts",
    "questions",
    "components",
    "progress",
    "graph",
]
