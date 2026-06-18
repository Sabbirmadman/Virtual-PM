"""Requirement service: list/get/update (tenant-scoped). Status changes go through the
state machine (never mutate ``Requirement.status`` directly)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Requirement, RequirementVersion
from app.models.enums import RequirementStatus
from app.schemas.requirements import RequirementUpdate
from app.services.common import fetch_scoped, record_event
from app.state.machine import (
    TransitionError,
    gate_blockers,
    transition_requirement,
)


async def list_requirements(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    status: RequirementStatus | None = None,
    feature_id: uuid.UUID | None = None,
) -> list[Requirement]:
    stmt = select(Requirement).where(Requirement.project_id == project_id)
    if status is not None:
        stmt = stmt.where(Requirement.status == status)
    if feature_id is not None:
        stmt = stmt.where(Requirement.feature_id == feature_id)
    stmt = stmt.order_by(Requirement.req_key)
    return list((await session.execute(stmt)).scalars().all())


async def get_requirement(
    session: AsyncSession, project_id: uuid.UUID, requirement_id: uuid.UUID
) -> Requirement:
    return await fetch_scoped(session, Requirement, project_id, requirement_id)


async def update_requirement(
    session: AsyncSession,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    data: RequirementUpdate,
    *,
    actor: str = "api",
) -> Requirement:
    """Apply field edits and (if requested) a state-machine transition.

    Raises :class:`app.state.machine.TransitionError` if the requested status change is illegal
    or gated.
    """
    req = await fetch_scoped(session, Requirement, project_id, requirement_id)

    changed: dict = {}
    if data.title is not None and data.title != req.title:
        req.title = data.title
        changed["title"] = data.title
    if data.current_text is not None and data.current_text != req.current_text:
        req.current_text = data.current_text
        changed["current_text"] = True
    if data.feature_id is not None and data.feature_id != req.feature_id:
        req.feature_id = data.feature_id
        changed["feature_id"] = str(data.feature_id)
    if data.readiness is not None and data.readiness != req.readiness:
        req.readiness = data.readiness
        changed["readiness"] = str(data.readiness)

    if changed:
        record_event(
            session,
            project_id=project_id,
            entity_type="requirement",
            entity_id=req.id,
            action="updated",
            payload=changed,
            actor=actor,
        )

    # Status transition goes through the state machine (validates + gates + audits).
    if data.status is not None and data.status != req.status:
        await transition_requirement(
            session,
            req,
            data.status,
            actor=actor,
            reason=data.reason or "updated via API",
        )

    await session.flush()
    return req


async def requirement_gate_blockers(
    session: AsyncSession, project_id: uuid.UUID, requirement_id: uuid.UUID
) -> list[str]:
    """Expose the gate blockers for a requirement (empty list = clear)."""
    req = await fetch_scoped(session, Requirement, project_id, requirement_id)
    return await gate_blockers(session, req)


async def list_versions(
    session: AsyncSession, project_id: uuid.UUID, requirement_id: uuid.UUID
) -> list[RequirementVersion]:
    # Ensure the requirement is in this project before listing its versions.
    await fetch_scoped(session, Requirement, project_id, requirement_id)
    stmt = (
        select(RequirementVersion)
        .where(
            RequirementVersion.project_id == project_id,
            RequirementVersion.requirement_id == requirement_id,
        )
        .order_by(RequirementVersion.created_at)
    )
    return list((await session.execute(stmt)).scalars().all())


__all__ = [
    "TransitionError",
    "list_requirements",
    "get_requirement",
    "update_requirement",
    "requirement_gate_blockers",
    "list_versions",
]
