"""Sources router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.schemas.sources import SourceCreate, SourceRead
from app.services import sources as sources_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/sources", tags=["sources"])


@router.post("", response_model=SourceRead, status_code=status.HTTP_202_ACCEPTED)
async def create_source(
    project_id: uuid.UUID,
    data: SourceCreate,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> SourceRead:
    try:
        source, enqueued = await sources_service.create_source(session, project_id, data)
    except NotFoundError as exc:
        raise http_404(exc)
    if not enqueued:
        # Persisted, but the worker layer was unavailable to pick it up.
        response.headers["X-Processing"] = "queued (worker unavailable)"
    return SourceRead.model_validate(source)


@router.post("/upload", response_model=SourceRead, status_code=status.HTTP_202_ACCEPTED)
async def upload_source(
    project_id: uuid.UUID,
    response: Response,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> SourceRead:
    """Upload a client artifact (PDF/DOCX/HTML/MD/TXT/image/transcript) as a Source.

    Text-like files extract immediately; binary files are stored for the multimodal parser.
    """
    content = await file.read()
    try:
        source, enqueued = await sources_service.create_uploaded_source(
            session, project_id, filename=file.filename or "upload.txt", content=content
        )
    except NotFoundError as exc:
        raise http_404(exc)
    if not enqueued:
        response.headers["X-Processing"] = "queued (worker unavailable)"
    return SourceRead.model_validate(source)


@router.get("", response_model=list[SourceRead])
async def list_sources(
    project_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> list[SourceRead]:
    sources = await sources_service.list_sources(session, project_id)
    return [SourceRead.model_validate(s) for s in sources]


@router.get("/{source_id}", response_model=SourceRead)
async def get_source(
    project_id: uuid.UUID,
    source_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> SourceRead:
    try:
        source = await sources_service.get_source(session, project_id, source_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return SourceRead.model_validate(source)
