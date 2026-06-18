"""[C] Extraction — turn each chunk into Extraction rows (EARS + user story + AC).

For every chunk we ask the LLM for an ``ExtractionResult`` (a list of atomic
requirements). When the LLM is unavailable we degrade to a single naive extraction
per chunk (raw text only) so the pipeline still produces rows offline. Embeddings
are computed in one batch via the embeddings layer (which itself falls back to a
deterministic hash when the HTTP service is down).
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.models import Extraction, Source
from app.pipeline import _llm
from app.pipeline.ingest import chunk_text

logger = logging.getLogger(__name__)

_EXTRACT_SYSTEM = (
    "You are a requirements analyst. Extract atomic, testable requirements from the "
    "provided text. For each, produce EARS syntax ('the system shall ...'), a user "
    "story, Given/When/Then acceptance criteria, and a verbatim source quote. Tag a "
    "best-guess parent goal and feature. Do not invent requirements not supported by "
    "the text."
)


def _naive_extractions(chunk: str):
    """Offline fallback: one minimal extraction per non-trivial chunk."""
    text = chunk.strip()
    if not text:
        return []
    return [
        {
            "raw_text": text,
            "ears_text": "",
            "user_story": "",
            "acceptance_criteria": [],
            "goal_hint": "",
            "feature_hint": "",
            "confidence": 0.0,
            "source_quote": text[:240],
        }
    ]


async def extract_requirements(session, source_id: uuid.UUID | str) -> list[Extraction]:
    """Create Extraction rows for a (already-parsed) Source. Returns the new rows.

    Re-derives chunks from ``source.parsed_text`` so this can run standalone after
    ingest. PROPOSE-only: it never promotes extractions to Requirements.
    """
    source = await session.get(Source, source_id)
    if source is None:
        logger.warning("extract_requirements: no Source with id=%s", source_id)
        return []
    if not source.parsed_text:
        logger.info("extract_requirements: source %s has no parsed_text", source_id)
        return []

    chunks = chunk_text(source.parsed_text)
    if not chunks:
        return []

    # Build the LLM client once (may be None offline).
    project = await session.get(_project_model(), source.project_id)
    client = _llm.get_client(project) if project is not None else None

    # Local import keeps the optional LLM-schema dependency out of module import.
    try:
        from app.llm.schemas import ExtractionResult
    except Exception:
        ExtractionResult = None  # type: ignore

    new_rows: list[Extraction] = []
    for idx, chunk in enumerate(chunks):
        items = None
        if client is not None and ExtractionResult is not None:
            result = await _llm.call(
                client, "extract", chunk, ExtractionResult, system=_EXTRACT_SYSTEM
            )
            if result is not None:
                items = [r.model_dump() for r in getattr(result, "requirements", [])]
        # Fall back to a naive extraction when the LLM is absent OR returned nothing
        # (e.g. the offline stub yields an empty list) so chunks aren't silently dropped.
        if not items:
            items = _naive_extractions(chunk)

        for item in items:
            quote = item.get("source_quote") or ""
            extraction = Extraction(
                project_id=source.project_id,
                source_id=source.id,
                source_span={
                    "chunk_index": idx,
                    "quote": quote,
                    "page": None,
                    "start": None,
                    "end": None,
                },
                raw_text=item.get("raw_text") or chunk,
                ears_text=item.get("ears_text") or None,
                user_story=item.get("user_story") or None,
                acceptance_criteria=item.get("acceptance_criteria") or [],
                goal_hint=item.get("goal_hint") or None,
                feature_hint=item.get("feature_hint") or None,
                confidence=item.get("confidence"),
            )
            session.add(extraction)
            new_rows.append(extraction)

    await session.flush()

    # Embed each extraction's most informative text in one batch.
    embed_inputs = [
        (r.ears_text or r.raw_text or "") for r in new_rows
    ]
    vectors = await _llm.embed_texts(embed_inputs)
    if vectors and len(vectors) == len(new_rows):
        for row, vec in zip(new_rows, vectors):
            row.embedding = vec
        await session.flush()
    else:
        logger.info("extract_requirements: embeddings unavailable for source %s", source_id)

    return new_rows


def _project_model():
    from app.models import Project

    return Project
