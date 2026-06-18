"""Conflict service: list/get + resolve transition."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conflict
from app.models.enums import ConflictStatus
from app.services.common import fetch_scoped, record_event, utcnow


async def list_conflicts(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    status: ConflictStatus | None = None,
    requirement_id: uuid.UUID | None = None,
) -> list[Conflict]:
    stmt = select(Conflict).where(Conflict.project_id == project_id)
    if status is not None:
        stmt = stmt.where(Conflict.status == status)
    if requirement_id is not None:
        stmt = stmt.where(
            (Conflict.req_a_id == requirement_id) | (Conflict.req_b_id == requirement_id)
        )
    stmt = stmt.order_by(Conflict.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


async def get_conflict(
    session: AsyncSession, project_id: uuid.UUID, conflict_id: uuid.UUID
) -> Conflict:
    return await fetch_scoped(session, Conflict, project_id, conflict_id)


async def resolve_conflict(
    session: AsyncSession,
    project_id: uuid.UUID,
    conflict_id: uuid.UUID,
    *,
    actor: str | None = None,
    reason: str | None = None,
) -> Conflict:
    conflict = await fetch_scoped(session, Conflict, project_id, conflict_id)
    conflict.status = ConflictStatus.RESOLVED
    record_event(
        session,
        project_id=project_id,
        entity_type="conflict",
        entity_id=conflict.id,
        action="resolved",
        payload={"reason": reason, "at": utcnow().isoformat()},
        actor=actor or "api",
    )
    await session.flush()
    return conflict
