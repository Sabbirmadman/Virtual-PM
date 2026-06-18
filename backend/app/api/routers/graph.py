"""Graph router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.schemas.graph import GraphSlice
from app.services import graph as graph_service
from app.services.common import NotFoundError, get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/graph", tags=["graph"])


@router.get("", response_model=GraphSlice)
async def get_graph(
    project_id: uuid.UUID,
    dimension: str | None = Query(
        default=None,
        description="Cluster dimension (goal/feature/data_entity/screen/component/source).",
    ),
    session: AsyncSession = Depends(get_session),
) -> GraphSlice:
    try:
        await get_project_or_404(session, project_id)
    except NotFoundError as exc:
        raise http_404(exc)
    data = await graph_service.graph_slice(session, project_id, dimension=dimension)
    return GraphSlice.model_validate(data)
