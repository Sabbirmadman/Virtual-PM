"""Requirements router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404, http_422
from app.db.session import get_session
from app.models.enums import RequirementStatus
from app.schemas.requirements import (
    GateStatus,
    RequirementRead,
    RequirementUpdate,
    RequirementVersionRead,
)
from app.services import requirements as req_service
from app.services.common import NotFoundError
from app.state.machine import TransitionError

router = APIRouter(prefix="/projects/{project_id}/requirements", tags=["requirements"])


@router.get("", response_model=list[RequirementRead])
async def list_requirements(
    project_id: uuid.UUID,
    status: RequirementStatus | None = Query(default=None),
    feature_id: uuid.UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[RequirementRead]:
    reqs = await req_service.list_requirements(
        session, project_id, status=status, feature_id=feature_id
    )
    return [RequirementRead.model_validate(r) for r in reqs]


@router.get("/{requirement_id}", response_model=RequirementRead)
async def get_requirement(
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> RequirementRead:
    try:
        req = await req_service.get_requirement(session, project_id, requirement_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return RequirementRead.model_validate(req)


@router.patch("/{requirement_id}", response_model=RequirementRead)
async def update_requirement(
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    data: RequirementUpdate,
    session: AsyncSession = Depends(get_session),
) -> RequirementRead:
    try:
        req = await req_service.update_requirement(
            session, project_id, requirement_id, data
        )
    except NotFoundError as exc:
        raise http_404(exc)
    except TransitionError as exc:
        raise http_422(exc)
    return RequirementRead.model_validate(req)


@router.get("/{requirement_id}/gate", response_model=GateStatus)
async def get_gate(
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> GateStatus:
    try:
        blockers = await req_service.requirement_gate_blockers(
            session, project_id, requirement_id
        )
    except NotFoundError as exc:
        raise http_404(exc)
    return GateStatus(clear=not blockers, blockers=blockers)


@router.get("/{requirement_id}/versions", response_model=list[RequirementVersionRead])
async def list_versions(
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[RequirementVersionRead]:
    try:
        versions = await req_service.list_versions(session, project_id, requirement_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return [RequirementVersionRead.model_validate(v) for v in versions]
