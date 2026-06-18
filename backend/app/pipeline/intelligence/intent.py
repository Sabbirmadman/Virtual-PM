"""D5 — Intent / direction synthesis.

Reads the project's goals + recent change history, asks the LLM for an
``IntentSummary`` (vision + current direction + confidence + shifted flag), and
upserts the project's ``ProjectIntent``. If the direction shifted, writes a
``DirectionEvent`` recording the before/after narrative. Offline it degrades to a
trivial summary derived from goal titles so the row still exists.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import desc, select

from app.models import (
    ChangeProposal,
    DirectionEvent,
    Goal,
    Project,
    ProjectIntent,
)
from app.pipeline import _llm

logger = logging.getLogger(__name__)

_INTENT_SYSTEM = (
    "You are a product strategist. From the goals and recent changes, synthesize a "
    "concise product vision summary and a 'current direction' narrative. Set shifted "
    "true only if the direction meaningfully changed from the prior direction."
)


async def synthesize_intent(session, project_id: uuid.UUID | str) -> ProjectIntent | None:
    """Upsert ProjectIntent for a project; log a DirectionEvent on a shift."""
    goals = (
        await session.execute(select(Goal).where(Goal.project_id == project_id))
    ).scalars().all()

    recent_changes = (
        await session.execute(
            select(ChangeProposal)
            .where(ChangeProposal.project_id == project_id)
            .order_by(desc(ChangeProposal.created_at))
            .limit(20)
        )
    ).scalars().all()

    # Existing intent (most recent) — the one we upsert.
    intent = (
        await session.execute(
            select(ProjectIntent)
            .where(ProjectIntent.project_id == project_id)
            .order_by(desc(ProjectIntent.updated_at))
            .limit(1)
        )
    ).scalars().first()

    prev_direction = intent.current_direction if intent else None

    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import IntentSummary
    except Exception:
        IntentSummary = None  # type: ignore

    vision = ""
    direction = ""
    confidence = 0.0
    shifted = False

    if client is not None and IntentSummary is not None:
        summary = await _llm.call(
            client,
            "draft",
            _intent_prompt(goals, recent_changes, prev_direction),
            IntentSummary,
            system=_INTENT_SYSTEM,
        )
        if summary is not None:
            vision = summary.vision_summary
            direction = summary.current_direction
            confidence = summary.confidence
            shifted = summary.shifted

    if not vision and not direction:
        # Offline fallback synthesis.
        titles = ", ".join(g.title for g in goals[:8]) or "No goals captured yet."
        vision = f"Building a product addressing: {titles}"
        direction = f"Current focus across {len(goals)} goal(s)."
        confidence = 0.3 if goals else 0.1
        shifted = bool(prev_direction) and prev_direction != direction

    if intent is None:
        intent = ProjectIntent(project_id=project_id)
        session.add(intent)
    intent.vision_summary = vision
    intent.current_direction = direction
    intent.confidence = confidence
    await session.flush()

    if shifted and prev_direction and prev_direction != direction:
        session.add(
            DirectionEvent(
                project_id=project_id,
                intent_id=intent.id,
                summary="Project direction shifted.",
                prev_direction=prev_direction,
                new_direction=direction,
            )
        )
        await session.flush()

    return intent


def _intent_prompt(goals, changes, prev_direction) -> str:
    goal_lines = "\n".join(f"- {g.title}: {g.description or ''}" for g in goals) or "(none)"
    change_lines = "\n".join(
        f"- [{c.kind}] {(c.after or c.before or '')[:160]}" for c in changes
    ) or "(none)"
    return (
        f"PRIOR DIRECTION:\n{prev_direction or '(none)'}\n\n"
        f"GOALS:\n{goal_lines}\n\n"
        f"RECENT CHANGES:\n{change_lines}\n\n"
        "Synthesize the vision and current direction."
    )
