"""API router aggregation.

``app.main`` imports ``api_router`` and mounts it at ``/api``. Every tenant-scoped resource is
nested under ``/projects/{project_id}/...``; the projects resource itself is at the root.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.routers import (
    components,
    conflicts,
    graph,
    progress,
    projects,
    proposals,
    questions,
    requirements,
    sources,
)

api_router = APIRouter()
api_router.include_router(projects.router)
api_router.include_router(sources.router)
api_router.include_router(requirements.router)
api_router.include_router(proposals.router)
api_router.include_router(conflicts.router)
api_router.include_router(questions.router)
api_router.include_router(components.router)
api_router.include_router(progress.router)
api_router.include_router(graph.router)

__all__ = ["api_router"]
