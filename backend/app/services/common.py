"""Shared service helpers: project-scoped fetch utilities and the not-found error."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Event, Project


class NotFoundError(Exception):
    """Raised when a tenant-scoped entity does not exist (mapped to HTTP 404 by routers)."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def get_project_or_404(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"project {project_id} not found")
    return project


async def fetch_scoped(session: AsyncSession, model, project_id: uuid.UUID, entity_id: uuid.UUID):
    """Fetch one row of ``model`` by id, asserting it belongs to ``project_id``."""
    stmt = select(model).where(model.id == entity_id, model.project_id == project_id)
    obj = (await session.execute(stmt)).scalar_one_or_none()
    if obj is None:
        raise NotFoundError(
            f"{model.__name__} {entity_id} not found in project {project_id}"
        )
    return obj


def record_event(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    payload: dict | None = None,
    actor: str | None = None,
) -> Event:
    """Append an audit Event (caller commits)."""
    event = Event(
        project_id=project_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        payload=payload or {},
        actor=actor,
    )
    session.add(event)
    return event
