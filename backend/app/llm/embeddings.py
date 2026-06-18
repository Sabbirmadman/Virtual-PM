"""Embedding access for the pipeline.

Primary path: POST to the BGE-M3 HTTP service at ``settings.embeddings_url``
(``/embed``) with ``{"texts": [...]}`` expecting ``{"embeddings": [[...]]}``.

Fallback path: on ANY failure (service unreachable, bad response, timeout) we
return a DETERMINISTIC hash-based pseudo-embedding of dimension
``settings.embeddings_dim``, L2-normalized. This keeps the whole system running
offline in dev (same input -> same vector) without ever raising to callers.
"""
from __future__ import annotations

import hashlib
import logging
import math
import struct

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Endpoint + timeout are derived from settings at call time so tests/dev can patch.
_EMBED_PATH = "/embed"
_TIMEOUT_SECONDS = 30.0


def _hash_embedding(text: str, dim: int) -> list[float]:
    """Deterministic, normalized pseudo-embedding from a text's hash.

    Expands SHA-256 digests (counter-mode) into ``dim`` floats in [-1, 1] and
    L2-normalizes. Pure function: identical text -> identical vector, so it is a
    stable stand-in for a real embedding in offline/dev mode.
    """
    if dim <= 0:
        return []

    values: list[float] = []
    counter = 0
    base = text.encode("utf-8")
    while len(values) < dim:
        digest = hashlib.sha256(base + struct.pack(">I", counter)).digest()
        # 8 bytes -> one double per chunk; 32-byte digest yields 4 floats.
        for i in range(0, len(digest), 8):
            if len(values) >= dim:
                break
            (raw,) = struct.unpack(">Q", digest[i : i + 8])
            # Map uint64 into [-1, 1).
            values.append((raw / 2**63) - 1.0)
        counter += 1

    norm = math.sqrt(sum(v * v for v in values))
    if norm == 0.0:
        # Degenerate (essentially impossible) — return a unit vector on axis 0.
        out = [0.0] * dim
        out[0] = 1.0
        return out
    return [v / norm for v in values]


def _fallback_embeddings(texts: list[str]) -> list[list[float]]:
    return [_hash_embedding(t, settings.embeddings_dim) for t in texts]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts, returning one vector per input (order-preserving).

    Never raises for transport/service problems — falls back to deterministic
    hash embeddings so callers always get usable vectors.
    """
    if not texts:
        return []

    url = settings.embeddings_url.rstrip("/") + _EMBED_PATH
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            resp = await client.post(url, json={"texts": texts})
            resp.raise_for_status()
            data = resp.json()
        embeddings = data["embeddings"]
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise ValueError(
                f"embeddings service returned {len(embeddings) if isinstance(embeddings, list) else '?'} "
                f"vectors for {len(texts)} texts"
            )
        return embeddings
    except Exception as exc:  # noqa: BLE001 - intentional broad catch -> deterministic fallback
        logger.warning(
            "embeddings service unavailable (%s); using deterministic hash fallback "
            "(dim=%d) for %d text(s)",
            exc,
            settings.embeddings_dim,
            len(texts),
        )
        return _fallback_embeddings(texts)


async def embed_text(text: str) -> list[float]:
    """Embed a single text. Convenience wrapper over :func:`embed_texts`."""
    result = await embed_texts([text])
    return result[0] if result else _hash_embedding(text, settings.embeddings_dim)


__all__ = ["embed_texts", "embed_text"]
