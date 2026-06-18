"""Component service: list/get + consumers (requirements that use/share a component)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Component, Requirement, RequirementLink
from app.models.enums import LinkTargetType
from app.services.common import fetch_scoped


async def list_components(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    is_shared: bool | None = None,
) -> list[Component]:
    stmt = select(Component).where(Component.project_id == project_id)
    if is_shared is not None:
        stmt = stmt.where(Component.is_shared == is_shared)
    stmt = stmt.order_by(Component.name)
    return list((await session.execute(stmt)).scalars().all())


async def get_component(
    session: AsyncSession, project_id: uuid.UUID, component_id: uuid.UUID
) -> Component:
    return await fetch_scoped(session, Component, project_id, component_id)


async def get_component_consumers(
    session: AsyncSession, project_id: uuid.UUID, component_id: uuid.UUID
) -> list[dict]:
    """Requirements linked to a component via RequirementLink (target_type=component).

    Returns a list of dicts ``{requirement_id, req_key, title, relation}``.
    """
    # Validate the component belongs to the project.
    await fetch_scoped(session, Component, project_id, component_id)

    stmt = (
        select(Requirement, RequirementLink.relation)
        .join(RequirementLink, RequirementLink.from_req_id == Requirement.id)
        .where(
            RequirementLink.project_id == project_id,
            RequirementLink.target_type == LinkTargetType.COMPONENT,
            RequirementLink.target_id == component_id,
        )
        .order_by(Requirement.req_key)
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "requirement_id": req.id,
            "req_key": req.req_key,
            "title": req.title,
            "relation": str(relation),
        }
        for req, relation in rows
    ]
