"""Source service: store a Source (metadata + raw text/uri) and trigger processing.

Processing is enqueued via the worker layer (``app.workers.tasks.process_source``) when it is
available; if the worker module is not present yet, the source is still persisted and the caller
degrades to a "queued (worker unavailable)" response.
"""
from __future__ import annotations

import logging
import pathlib
import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Source
from app.models.enums import SourceType
from app.schemas.sources import SourceCreate
from app.services.common import get_project_or_404, record_event, utcnow

log = logging.getLogger("virtual_pm.services.sources")

# Map file extensions to the Source type vocabulary.
_EXT_TO_TYPE: dict[str, SourceType] = {
    "pdf": SourceType.PDF,
    "docx": SourceType.DOCX,
    "doc": SourceType.DOCX,
    "html": SourceType.HTML,
    "htm": SourceType.HTML,
    "md": SourceType.MD,
    "markdown": SourceType.MD,
    "txt": SourceType.TXT,
    "text": SourceType.TXT,
    "png": SourceType.IMAGE,
    "jpg": SourceType.IMAGE,
    "jpeg": SourceType.IMAGE,
    "gif": SourceType.IMAGE,
    "webp": SourceType.IMAGE,
    "vtt": SourceType.TRANSCRIPT,
    "srt": SourceType.TRANSCRIPT,
}
# Types we can already turn into text without a heavyweight parser (Wave 1).
_TEXT_TYPES = {SourceType.TXT, SourceType.MD, SourceType.HTML, SourceType.TRANSCRIPT}


async def create_source(
    session: AsyncSession, project_id: uuid.UUID, data: SourceCreate
) -> tuple[Source, bool]:
    """Persist a Source and attempt to enqueue processing.

    Returns ``(source, enqueued)`` where ``enqueued`` is False if the worker layer was
    unavailable (the API then returns 202 "queued (worker unavailable)").
    """
    await get_project_or_404(session, project_id)

    source = Source(
        project_id=project_id,
        type=data.type,
        channel=data.channel,
        original_uri=data.original_uri,
        parsed_text=data.parsed_text,
        lang=data.lang,
        received_at=utcnow(),
        status="pending",
    )
    session.add(source)
    await session.flush()

    record_event(
        session,
        project_id=project_id,
        entity_type="source",
        entity_id=source.id,
        action="created",
        payload={"type": str(source.type), "channel": source.channel},
        actor="api",
    )

    # Commit the Source before triggering processing so the worker can see a persisted row.
    # This matters for BOTH paths: the SAQ worker (separate process) and the inline fallback
    # (separate session) each open their own connection and would otherwise race a row that is
    # still uncommitted in this request's transaction. (SessionFactory uses expire_on_commit=False,
    # so ``source`` stays usable for the response after the commit.)
    await session.commit()

    enqueued = await _enqueue_processing(source.id)
    return source, enqueued


async def create_uploaded_source(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    filename: str,
    content: bytes,
    channel: str = "upload",
) -> tuple[Source, bool]:
    """Persist an uploaded file as a Source and trigger processing.

    The raw bytes are saved to ``settings.uploads_dir`` (a shared volume the worker can read),
    and ``original_uri`` points at that file. Text-like files (txt/md/html/transcript) are decoded
    into ``parsed_text`` immediately so they extract right away; binary files (pdf/docx/images) are
    stored for the multimodal parser (Docling/OCR/vision) and processed by the worker.
    """
    await get_project_or_404(session, project_id)

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    stype = _EXT_TO_TYPE.get(ext, SourceType.TXT)

    uploads = pathlib.Path(settings.uploads_dir)
    uploads.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120] or "upload"
    saved = uploads / f"{uuid.uuid4().hex}_{safe}"
    saved.write_bytes(content)

    parsed_text: str | None = None
    if stype in _TEXT_TYPES:
        parsed_text = content.decode("utf-8", errors="ignore")

    source = Source(
        project_id=project_id,
        type=stype,
        channel=channel,
        original_uri=str(saved),
        parsed_text=parsed_text,
        received_at=utcnow(),
        status="pending",
    )
    session.add(source)
    await session.flush()

    record_event(
        session,
        project_id=project_id,
        entity_type="source",
        entity_id=source.id,
        action="uploaded",
        payload={"type": str(source.type), "filename": filename, "bytes": len(content)},
        actor="api",
    )
    await session.commit()

    enqueued = await _enqueue_processing(source.id)
    return source, enqueued


async def _enqueue_processing(source_id: uuid.UUID) -> bool:
    """Best-effort enqueue of the ingest/intelligence pipeline for a source.

    Imported locally and defensively so this module imports even before Agent D's worker
    layer exists. Returns True if the task was enqueued.
    """
    try:
        from app.workers.tasks import process_source  # type: ignore
    except Exception:  # pragma: no cover - worker layer not built yet
        log.info("worker layer unavailable; source %s left pending", source_id)
        return False

    try:
        result = process_source(source_id)
        if hasattr(result, "__await__"):
            await result  # type: ignore[func-returns-value]
        return True
    except Exception as exc:  # pragma: no cover - enqueue failure degrades gracefully
        log.warning("failed to enqueue processing for source %s: %s", source_id, exc)
        return False


async def list_sources(session: AsyncSession, project_id: uuid.UUID) -> list[Source]:
    stmt = (
        select(Source)
        .where(Source.project_id == project_id)
        .order_by(Source.received_at.desc().nullslast(), Source.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_source(
    session: AsyncSession, project_id: uuid.UUID, source_id: uuid.UUID
) -> Source:
    from app.services.common import fetch_scoped

    return await fetch_scoped(session, Source, project_id, source_id)
