"""Defensive accessors for the optional LLM layer (``app.llm``).

The LLM layer is built by another agent. We import it lazily and tolerate it being
absent or misconfigured so the pipeline always runs offline. Each helper returns
``None`` (or a fallback) when the LLM is unavailable; callers must handle that.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def get_client(project: Any):
    """Return an LLMClient for the project, or None if the LLM layer is unavailable."""
    try:
        from app.llm.client import get_llm_client  # local import: optional layer
    except Exception as exc:
        logger.debug("LLM client unavailable: %s", exc)
        return None
    try:
        return get_llm_client(project)
    except Exception as exc:
        logger.warning("get_llm_client failed: %s", exc)
        return None


async def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Embed a batch of texts, or None if embeddings are unavailable.

    ``app.llm.embeddings.embed_texts`` already provides a deterministic hash-based
    fallback when the HTTP service is down, so this normally succeeds offline.
    """
    if not texts:
        return []
    try:
        from app.llm.embeddings import embed_texts as _embed
    except Exception as exc:
        logger.debug("Embeddings layer unavailable: %s", exc)
        return None
    try:
        return await _embed(texts)
    except Exception as exc:
        logger.warning("embed_texts failed: %s", exc)
        return None


async def embed_one(text: str) -> list[float] | None:
    result = await embed_texts([text])
    if result:
        return result[0]
    return None


async def call(client, method: str, prompt: str, response_model, *, system: str | None = None):
    """Invoke an LLM method (extract/classify/adjudicate/draft) defensively.

    Returns a populated ``response_model`` instance, or None if the call fails.
    """
    if client is None:
        return None
    fn = getattr(client, method, None)
    if fn is None:
        logger.debug("LLM client has no method %s", method)
        return None
    try:
        return await fn(prompt, response_model, system=system)
    except Exception as exc:
        logger.warning("LLM %s call failed: %s", method, exc)
        return None
