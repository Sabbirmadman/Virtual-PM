"""D3 — Conflict detection.

Two-phase: (1) candidate requirement pairs via embedding similarity + naive entity
overlap; (2) LLM adjudication (``ConflictVerdict``) to confirm a real contradiction.
Confirmed conflicts become ``Conflict`` rows (status=open). Offline (no LLM) we are
conservative: a candidate is only recorded as a conflict if a cheap antonym/negation
heuristic fires, to avoid flooding the queue with false positives.
"""
from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy import or_, select

from app.models import Conflict, Project, Requirement
from app.models.enums import ConflictStatus, RequirementStatus
from app.pipeline import _llm
from app.pipeline.intelligence._vectors import cosine

logger = logging.getLogger(__name__)

CANDIDATE_THRESHOLD = 0.55
_STOPWORDS = {
    "the", "shall", "system", "a", "an", "of", "to", "and", "or", "for", "in",
    "on", "with", "be", "is", "are", "user", "users", "must", "should", "when",
    "if", "then", "that", "this", "it", "as", "at", "by", "from",
}
_NEGATION = re.compile(r"\b(not|no|never|without|cannot|can't|disable|disallow|forbid|prevent)\b", re.I)

_CONFLICT_SYSTEM = (
    "You decide whether two requirements genuinely contradict each other (cannot both "
    "be satisfied). If so, classify the contradiction type and explain it briefly."
)


def _entities(text: str) -> set[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", (text or "").lower())
    return {t for t in tokens if t not in _STOPWORDS}


def _heuristic_conflict(a: str, b: str, overlap: set[str]) -> bool:
    """Cheap offline check: shared subject + opposing negation polarity."""
    if not overlap:
        return False
    a_neg = bool(_NEGATION.search(a or ""))
    b_neg = bool(_NEGATION.search(b or ""))
    return a_neg != b_neg


async def detect_conflicts(session, project_id: uuid.UUID | str) -> list[Conflict]:
    """Detect contradictions among a project's requirements. Returns new Conflicts."""
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
            )
        )
    ).scalars().all()
    reqs = [r for r in reqs if r.embedding is not None]
    if len(reqs) < 2:
        return []

    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import ConflictVerdict
    except Exception:
        ConflictVerdict = None  # type: ignore

    # Avoid duplicating already-recorded conflicts.
    existing = (
        await session.execute(
            select(Conflict.req_a_id, Conflict.req_b_id).where(
                Conflict.project_id == project_id
            )
        )
    ).all()
    existing_pairs = {frozenset((a, b)) for a, b in existing}

    entities = {r.id: _entities(r.current_text or r.title or "") for r in reqs}
    created: list[Conflict] = []

    for i in range(len(reqs)):
        for j in range(i + 1, len(reqs)):
            ra, rb = reqs[i], reqs[j]
            if frozenset((ra.id, rb.id)) in existing_pairs:
                continue
            sim = cosine(ra.embedding, rb.embedding)
            if sim < CANDIDATE_THRESHOLD:
                continue
            overlap = entities[ra.id] & entities[rb.id]
            if not overlap:
                continue

            a_text = ra.current_text or ra.title or ""
            b_text = rb.current_text or rb.title or ""

            ctype = "semantic"
            explanation = "Candidate contradiction flagged by similarity + entity overlap."
            is_conflict: bool

            if client is not None and ConflictVerdict is not None:
                verdict = await _llm.call(
                    client,
                    "adjudicate",
                    _conflict_prompt(a_text, b_text),
                    ConflictVerdict,
                    system=_CONFLICT_SYSTEM,
                )
                if verdict is None:
                    is_conflict = _heuristic_conflict(a_text, b_text, overlap)
                else:
                    is_conflict = verdict.is_conflict
                    ctype = verdict.type or ctype
                    explanation = verdict.explanation or explanation
            else:
                is_conflict = _heuristic_conflict(a_text, b_text, overlap)

            if not is_conflict:
                continue

            conflict = Conflict(
                project_id=project_id,
                req_a_id=ra.id,
                req_b_id=rb.id,
                type=ctype,
                explanation=explanation,
                similarity=sim,
                status=ConflictStatus.OPEN,
            )
            session.add(conflict)
            existing_pairs.add(frozenset((ra.id, rb.id)))
            created.append(conflict)

    await session.flush()
    return created


def _conflict_prompt(a: str, b: str) -> str:
    return (
        "REQUIREMENT A:\n"
        f"{a}\n\n"
        "REQUIREMENT B:\n"
        f"{b}\n\n"
        "Do these two requirements contradict each other?"
    )
