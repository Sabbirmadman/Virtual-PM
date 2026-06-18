"""[A] Ingestion — parse a Source into normalized text and semantic-ish chunks.

Docling (pdf/docx) is used when available; otherwise we fall back to whatever text
the Source already carries (``parsed_text`` or a plain-text ``original_uri``). The
stage is intentionally resilient: missing optional parsers degrade to plain text so
a dev smoke run works fully offline.
"""
from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy import select

from app.models import Source

logger = logging.getLogger(__name__)

# Chunking: split on blank lines (paragraph-ish), then cap chunk size so a single
# huge paragraph still gets broken up. These are deliberately conservative.
_MAX_CHUNK_CHARS = 1200
_MIN_CHUNK_CHARS = 1  # keep even tiny chunks; extraction can decide they're empty

# File extensions Docling is worth trying for.
_DOCLING_EXTS = {".pdf", ".docx", ".doc", ".pptx", ".html", ".htm"}


def _detect_language(text: str) -> str | None:
    """Naive language detection. Defaults to 'en'; leaves None if it truly can't tell.

    Uses langdetect when importable, otherwise a cheap heuristic: if the text contains
    CJK characters we guess by script, else default to English. Returns None for empty
    text so callers can leave ``source.lang`` untouched.
    """
    if not text or not text.strip():
        return None
    try:  # optional dependency
        from langdetect import detect  # type: ignore

        return detect(text)
    except Exception:
        pass
    # Heuristic script detection (covers the v1 Japanese + English case).
    if re.search(r"[぀-ヿ一-鿿]", text):
        return "ja"
    return "en"


def _docling_parse(uri: str) -> str | None:
    """Try to parse a document with Docling. Returns markdown text or None on failure."""
    try:  # optional, heavy dependency — guard import
        from docling.document_converter import DocumentConverter  # type: ignore
    except Exception:
        logger.debug("Docling not available; falling back to plain text for %s", uri)
        return None
    try:
        converter = DocumentConverter()
        result = converter.convert(uri)
        return result.document.export_to_markdown()
    except Exception as exc:  # pragma: no cover - depends on external file/libs
        logger.warning("Docling parse failed for %s: %s", uri, exc)
        return None


def _looks_like_path(uri: str | None) -> bool:
    if not uri:
        return False
    lowered = uri.lower()
    return any(lowered.endswith(ext) for ext in _DOCLING_EXTS) or "/" in uri or "\\" in uri


def _read_plain_text(uri: str) -> str | None:
    """Best-effort read of a local plain-text file pointed to by original_uri."""
    try:
        with open(uri, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return None


def chunk_text(text: str) -> list[str]:
    """Paragraph/blank-line split with a size cap. Returns non-empty trimmed chunks."""
    if not text:
        return []
    # Split on one-or-more blank lines.
    paragraphs = re.split(r"\n\s*\n", text)
    chunks: list[str] = []
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(para) <= _MAX_CHUNK_CHARS:
            chunks.append(para)
            continue
        # Oversized paragraph: break on sentence boundaries, packing up to the cap.
        sentences = re.split(r"(?<=[.!?。!?])\s+", para)
        buf = ""
        for sentence in sentences:
            if not sentence:
                continue
            if len(buf) + len(sentence) + 1 > _MAX_CHUNK_CHARS and buf:
                chunks.append(buf.strip())
                buf = sentence
            else:
                buf = f"{buf} {sentence}".strip()
        if buf.strip():
            chunks.append(buf.strip())
    return [c for c in chunks if len(c) >= _MIN_CHUNK_CHARS]


async def ingest_source(session, source_id: uuid.UUID | str) -> list[str]:
    """Load a Source, produce ``parsed_text`` + chunks, set status='parsed'.

    Returns the list of chunk strings (also usable directly by the extract stage).
    Never raises for a missing parser — degrades to plain text. On a genuinely
    unloadable source it marks status='failed' and returns an empty list.
    """
    source = await session.get(Source, source_id)
    if source is None:
        logger.warning("ingest_source: no Source with id=%s", source_id)
        return []

    parsed_text: str | None = source.parsed_text

    # If we don't already have parsed text, try to derive it from original_uri.
    if not parsed_text and source.original_uri:
        uri = source.original_uri
        ext = "." + uri.rsplit(".", 1)[-1].lower() if "." in uri else ""
        if ext in _DOCLING_EXTS:
            parsed_text = _docling_parse(uri)
        if not parsed_text and _looks_like_path(uri):
            parsed_text = _read_plain_text(uri)
        # original_uri may itself carry inline text (Source built from a string).
        if not parsed_text and not _looks_like_path(uri):
            parsed_text = uri

    if not parsed_text:
        logger.warning("ingest_source: could not derive text for source %s", source_id)
        source.status = "failed"
        await session.flush()
        return []

    source.parsed_text = parsed_text

    # Naive language detection — leave existing lang untouched if detection fails.
    detected = _detect_language(parsed_text)
    if detected and not source.lang:
        source.lang = detected

    source.status = "parsed"
    await session.flush()

    return chunk_text(parsed_text)
