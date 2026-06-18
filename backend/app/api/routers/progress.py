"""Progress router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.schemas.progress import GoalProgress, ProgressRead
from app.services import progress as progress_service
from app.services.common import NotFoundError, get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/progress", tags=["progress"])


@router.get("", response_model=ProgressRead)
async def get_progress(
    project_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> ProgressRead:
    try:
        await get_project_or_404(session, project_id)
    except NotFoundError as exc:
        raise http_404(exc)
    data = await progress_service.project_progress(session, project_id)
    return ProgressRead.model_validate(data)


@router.get("/goals", response_model=list[GoalProgress])
async def get_goal_progress(
    project_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> list[GoalProgress]:
    try:
        await get_project_or_404(session, project_id)
    except NotFoundError as exc:
        raise http_404(exc)
    data = await progress_service.goal_progress(session, project_id)
    return [GoalProgress.model_validate(g) for g in data]
