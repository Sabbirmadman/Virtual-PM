"""Small vector helpers shared by the intelligence passes (pure Python, no numpy).

Embeddings reach these helpers as plain ``list[float]`` (the JSON fallback / hash
embedder) OR as a ``numpy.ndarray`` (pgvector hydrates a real ``Vector`` column into a
numpy array). ``_as_list`` normalizes both — and crucially avoids ``if not vec`` /
``len(vec)`` truthiness checks, which raise ``ValueError`` on a multi-element ndarray.
"""
from __future__ import annotations

import math
from collections.abc import Sequence


def _as_list(vec) -> list[float] | None:
    """Normalize an embedding (list / tuple / numpy array / None) to a list of floats.

    Returns None for empty or unusable input. Tolerant of numpy arrays so the truthiness
    of a multi-element array is never evaluated directly.
    """
    if vec is None:
        return None
    tolist = getattr(vec, "tolist", None)
    if callable(tolist):  # numpy array (or anything array-like)
        vec = tolist()
    try:
        out = list(vec)
    except TypeError:
        return None
    return out or None


def cosine(a: Sequence[float] | None, b: Sequence[float] | None) -> float:
    """Cosine similarity of two equal-length vectors. Returns 0.0 on bad input."""
    a = _as_list(a)
    b = _as_list(b)
    if a is None or b is None or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def best_match(
    vec: Sequence[float] | None, candidates: list[tuple[object, Sequence[float] | None]]
) -> tuple[object | None, float]:
    """Return the (candidate_key, similarity) with the highest cosine to ``vec``."""
    best_key: object | None = None
    best_sim = -1.0
    for key, cand_vec in candidates:
        sim = cosine(vec, cand_vec)
        if sim > best_sim:
            best_sim = sim
            best_key = key
    if best_key is None:
        return None, 0.0
    return best_key, best_sim
