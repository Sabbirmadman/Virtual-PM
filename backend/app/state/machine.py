"""Requirement state machine + the readiness/conflict gate.

The state machine is the single place requirement status changes happen. Callers must use
:func:`transition_requirement` rather than mutating ``requirement.status`` directly so that the
transition table is enforced, the gate is checked, and an audit ``Event`` is recorded.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    GATED_STATUSES,
    REQUIREMENT_TRANSITIONS,
    ConflictStatus,
    QuestionStatus,
    Readiness,
    RequirementStatus,
)
from app.models.requirement import Requirement
from app.models.review import ClarificationQuestion, Conflict
from app.models.trace import Event

# A clarification question still blocks a requirement while it is in one of these statuses
# (i.e. it has not yet been answered).
_BLOCKING_QUESTION_STATUSES = {QuestionStatus.DRAFT, QuestionStatus.SENT}


class TransitionError(Exception):
    """Raised when a requested requirement status transition is invalid or gated."""


def can_transition(current: RequirementStatus, target: RequirementStatus) -> bool:
    """Return True if ``target`` is a legal next status from ``current`` per the transition table.

    This checks only the structural transition table — it does NOT evaluate the gate
    (open conflicts / blocking questions / readiness). Use :func:`transition_requirement`
    for a fully validated, gated, audited transition.
    """
    return target in REQUIREMENT_TRANSITIONS.get(current, set())


async def gate_blockers(session: AsyncSession, requirement: Requirement) -> list[str]:
    """Return human-readable reasons ``requirement`` cannot enter a gated status.

    An empty list means the gate is clear. Reasons cover: open conflicts referencing the
    requirement, unanswered/blocking clarification questions affecting it, and a readiness
    verdict that is not READY.
    """
    blockers: list[str] = []

    # 1. Open conflicts referencing this requirement (as either side).
    conflict_stmt = select(Conflict).where(
        Conflict.project_id == requirement.project_id,
        Conflict.status == ConflictStatus.OPEN,
        (Conflict.req_a_id == requirement.id) | (Conflict.req_b_id == requirement.id),
    )
    open_conflicts = (await session.execute(conflict_stmt)).scalars().all()
    for conflict in open_conflicts:
        other_id = (
            conflict.req_b_id if conflict.req_a_id == requirement.id else conflict.req_a_id
        )
        blockers.append(
            f"open conflict {conflict.id} with requirement {other_id}"
        )

    # 2. Unanswered/blocking clarification questions affecting this requirement.
    #    `affects` is a JSON list of requirement ids (stored as strings in JSON).
    question_stmt = select(ClarificationQuestion).where(
        ClarificationQuestion.project_id == requirement.project_id,
        ClarificationQuestion.status.in_(_BLOCKING_QUESTION_STATUSES),
    )
    req_id_str = str(requirement.id)
    for question in (await session.execute(question_stmt)).scalars().all():
        affects = question.affects or []
        if req_id_str in {str(a) for a in affects}:
            blockers.append(
                f"unanswered clarification question {question.id} affects this requirement"
            )

    # 3. Readiness must be READY.
    if requirement.readiness != Readiness.READY:
        blockers.append(
            f"readiness is {requirement.readiness} (must be {Readiness.READY})"
        )

    return blockers


async def transition_requirement(
    session: AsyncSession,
    requirement: Requirement,
    target: RequirementStatus,
    *,
    actor: str,
    reason: str,
) -> None:
    """Validate, gate, apply, and audit a requirement status transition.

    Raises :class:`TransitionError` if the transition is not allowed by
    ``REQUIREMENT_TRANSITIONS`` or, for a gated target status, if the gate is not clear.
    On success the requirement's ``status`` is updated and an append-only ``Event`` row is added
    to the session (the caller commits).
    """
    current = requirement.status

    if current == target:
        raise TransitionError(
            f"requirement {requirement.id} is already in status {target}"
        )

    if not can_transition(current, target):
        raise TransitionError(
            f"illegal transition for requirement {requirement.id}: {current} -> {target}"
        )

    if target in GATED_STATUSES:
        blockers = await gate_blockers(session, requirement)
        if blockers:
            raise TransitionError(
                f"requirement {requirement.id} cannot enter {target}: "
                + "; ".join(blockers)
            )

    requirement.status = target

    event = Event(
        project_id=requirement.project_id,
        entity_type="requirement",
        entity_id=requirement.id,
        action="status_transition",
        payload={
            "from": str(current),
            "to": str(target),
            "reason": reason,
        },
        actor=actor,
    )
    session.add(event)
