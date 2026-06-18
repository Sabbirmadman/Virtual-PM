"""Components router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.schemas.components import ComponentConsumerRead, ComponentRead
from app.services import components as components_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/components", tags=["components"])


@router.get("", response_model=list[ComponentRead])
async def list_components(
    project_id: uuid.UUID,
    is_shared: bool | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[ComponentRead]:
    components = await components_service.list_components(
        session, project_id, is_shared=is_shared
    )
    return [ComponentRead.model_validate(c) for c in components]


@router.get("/{component_id}", response_model=ComponentRead)
async def get_component(
    project_id: uuid.UUID,
    component_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ComponentRead:
    try:
        component = await components_service.get_component(session, project_id, component_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return ComponentRead.model_validate(component)


@router.get("/{component_id}/consumers", response_model=list[ComponentConsumerRead])
async def get_component_consumers(
    project_id: uuid.UUID,
    component_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[ComponentConsumerRead]:
    try:
        consumers = await components_service.get_component_consumers(
            session, project_id, component_id
        )
    except NotFoundError as exc:
        raise http_404(exc)
    return [ComponentConsumerRead.model_validate(c) for c in consumers]
