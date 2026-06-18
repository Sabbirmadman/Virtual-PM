"""Conflicts router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.models.enums import ConflictStatus
from app.schemas.conflicts import ConflictRead, ConflictResolve
from app.services import conflicts as conflicts_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/conflicts", tags=["conflicts"])


@router.get("", response_model=list[ConflictRead])
async def list_conflicts(
    project_id: uuid.UUID,
    status: ConflictStatus | None = Query(default=None),
    requirement_id: uuid.UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[ConflictRead]:
    conflicts = await conflicts_service.list_conflicts(
        session, project_id, status=status, requirement_id=requirement_id
    )
    return [ConflictRead.model_validate(c) for c in conflicts]


@router.get("/{conflict_id}", response_model=ConflictRead)
async def get_conflict(
    project_id: uuid.UUID,
    conflict_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ConflictRead:
    try:
        conflict = await conflicts_service.get_conflict(session, project_id, conflict_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return ConflictRead.model_validate(conflict)


@router.post("/{conflict_id}/resolve", response_model=ConflictRead)
async def resolve_conflict(
    project_id: uuid.UUID,
    conflict_id: uuid.UUID,
    data: ConflictResolve,
    session: AsyncSession = Depends(get_session),
) -> ConflictRead:
    try:
        conflict = await conflicts_service.resolve_conflict(
            session, project_id, conflict_id, actor=data.actor, reason=data.reason
        )
    except NotFoundError as exc:
        raise http_404(exc)
    return ConflictRead.model_validate(conflict)
