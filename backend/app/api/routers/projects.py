"""Projects router (tenant roots) — at the API root, not nested."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.schemas.projects import ProjectCreate, ProjectRead
from app.services import projects as projects_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    data: ProjectCreate, session: AsyncSession = Depends(get_session)
) -> ProjectRead:
    project = await projects_service.create_project(session, data)
    return ProjectRead.model_validate(project)


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: AsyncSession = Depends(get_session)) -> list[ProjectRead]:
    projects = await projects_service.list_projects(session)
    return [ProjectRead.model_validate(p) for p in projects]


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(
    project_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> ProjectRead:
    try:
        project = await projects_service.get_project(session, project_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return ProjectRead.model_validate(project)
