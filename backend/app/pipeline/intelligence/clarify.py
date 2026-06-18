"""D6 — Clarification drafting.

For every vague/needs-detail requirement, every open conflict, and (cheaply)
intent↔detail gaps, draft client-language clarification questions. LLM
``ClarificationDraft`` is used when available; offline we template a question from
the requirement text. Questions are written as ``ClarificationQuestion`` rows with
status=draft. PROPOSE-only.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.models import (
    ClarificationQuestion,
    Conflict,
    Project,
    Requirement,
)
from app.models.enums import (
    ConflictStatus,
    QuestionStatus,
    Readiness,
    RequirementStatus,
)
from app.pipeline import _llm

logger = logging.getLogger(__name__)

_CLARIFY_SYSTEM = (
    "You draft precise clarification questions for a client about ambiguous or "
    "conflicting requirements. Ask only what is needed to make the requirement "
    "buildable. Write in the requested output language."
)


async def draft_clarifications(session, project_id: uuid.UUID | str) -> list[ClarificationQuestion]:
    """Draft clarification questions for vague reqs and open conflicts. Returns rows."""
    project = await session.get(Project, project_id)
    output_lang = getattr(project, "default_output_lang", None) or "en"
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import ClarificationDraft
    except Exception:
        ClarificationDraft = None  # type: ignore

    # Existing affects-sets to avoid duplicate questions for the same requirement.
    existing = (
        await session.execute(
            select(ClarificationQuestion.affects).where(
                ClarificationQuestion.project_id == project_id
            )
        )
    ).scalars().all()
    already: set[str] = set()
    for affects in existing:
        for rid in (affects or []):
            already.add(str(rid))

    created: list[ClarificationQuestion] = []

    # 1) Vague / needs-detail requirements.
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
                Requirement.readiness.in_([Readiness.VAGUE, Readiness.NEEDS_DETAIL]),
            )
        )
    ).scalars().all()

    for req in reqs:
        if str(req.id) in already:
            continue
        text = req.current_text or req.title or ""
        questions = await _draft_questions(
            client, ClarificationDraft, output_lang, _req_prompt(text)
        )
        if not questions:
            questions = [
                f"Could you clarify the intended behavior for: '{(text or req.title)[:120]}'?"
            ]
        for q in questions:
            cq = ClarificationQuestion(
                project_id=project_id,
                text=q,
                lang=output_lang,
                affects=[str(req.id)],
                status=QuestionStatus.DRAFT,
            )
            session.add(cq)
            created.append(cq)
        already.add(str(req.id))

    # 2) Open conflicts.
    conflicts = (
        await session.execute(
            select(Conflict).where(
                Conflict.project_id == project_id,
                Conflict.status == ConflictStatus.OPEN,
            )
        )
    ).scalars().all()

    for conflict in conflicts:
        affects = sorted({str(conflict.req_a_id), str(conflict.req_b_id)})
        key = "|".join(affects)
        if key in already:
            continue
        questions = await _draft_questions(
            client,
            ClarificationDraft,
            output_lang,
            _conflict_prompt(conflict.explanation or ""),
        )
        if not questions:
            questions = [
                "Two requirements appear to conflict. Which behavior is correct, "
                "and should the other be removed or revised?"
            ]
        for q in questions:
            cq = ClarificationQuestion(
                project_id=project_id,
                text=q,
                lang=output_lang,
                affects=affects,
                status=QuestionStatus.DRAFT,
            )
            session.add(cq)
            created.append(cq)
        already.add(key)

    await session.flush()
    return created


async def _draft_questions(client, draft_model, lang, prompt) -> list[str]:
    if client is None or draft_model is None:
        return []
    result = await _llm.call(
        client, "draft", f"[output language: {lang}]\n{prompt}", draft_model, system=_CLARIFY_SYSTEM
    )
    if result is None:
        return []
    return [q for q in getattr(result, "questions", []) if q]


def _req_prompt(text: str) -> str:
    return f"This requirement is vague or incomplete:\n{text}\n\nDraft clarification questions."


def _conflict_prompt(explanation: str) -> str:
    return f"These requirements conflict:\n{explanation}\n\nDraft clarification questions."
