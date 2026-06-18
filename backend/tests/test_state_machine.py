"""Tests for the requirement state machine + readiness/conflict gate (app/state/machine.py).

The gate's core invariant ("vague != buildable"): a Requirement cannot enter a GATED status
(READY / IN_PROGRESS) unless readiness == READY, it has no open Conflict, and no unanswered
blocking ClarificationQuestion affects it.
"""
from __future__ import annotations

import uuid

import pytest

from app.models import (
    ClarificationQuestion,
    Conflict,
    Event,
    Project,
    Requirement,
)
from app.models.enums import (
    ConflictStatus,
    QuestionStatus,
    Readiness,
    RequirementStatus,
)
from app.state.machine import (
    TransitionError,
    can_transition,
    gate_blockers,
    transition_requirement,
)


async def _make_project(session) -> Project:
    project = Project(name="T", slug=f"t-{uuid.uuid4().hex[:8]}")
    session.add(project)
    await session.flush()
    return project


async def _make_requirement(session, project, **kw) -> Requirement:
    req = Requirement(
        project_id=project.id,
        req_key=kw.pop("req_key", f"REQ-{uuid.uuid4().hex[:4]}"),
        title=kw.pop("title", "A requirement"),
        current_text="The system shall do a thing.",
        status=kw.pop("status", RequirementStatus.DRAFT),
        readiness=kw.pop("readiness", Readiness.UNKNOWN),
        **kw,
    )
    session.add(req)
    await session.flush()
    return req


def test_can_transition_table():
    assert can_transition(RequirementStatus.DRAFT, RequirementStatus.READY)
    assert can_transition(RequirementStatus.READY, RequirementStatus.IN_PROGRESS)
    # Illegal: cannot jump straight from DRAFT to IN_PROGRESS.
    assert not can_transition(RequirementStatus.DRAFT, RequirementStatus.IN_PROGRESS)
    # REMOVED is terminal.
    assert not can_transition(RequirementStatus.REMOVED, RequirementStatus.DRAFT)


async def test_readiness_gate_blocks_ready(session):
    """readiness != READY → cannot transition to READY."""
    project = await _make_project(session)
    req = await _make_requirement(
        session, project, status=RequirementStatus.DRAFT, readiness=Readiness.VAGUE
    )

    blockers = await gate_blockers(session, req)
    assert any("readiness" in b for b in blockers)

    with pytest.raises(TransitionError):
        await transition_requirement(
            session, req, RequirementStatus.READY, actor="tester", reason="try"
        )
    assert req.status == RequirementStatus.DRAFT


async def test_open_conflict_blocks_ready(session):
    """An open Conflict on the requirement blocks READY even when readiness is READY."""
    project = await _make_project(session)
    req_a = await _make_requirement(session, project, readiness=Readiness.READY)
    req_b = await _make_requirement(session, project, readiness=Readiness.READY)

    conflict = Conflict(
        project_id=project.id,
        req_a_id=req_a.id,
        req_b_id=req_b.id,
        type="contradiction",
        explanation="A says X, B says not-X",
        status=ConflictStatus.OPEN,
    )
    session.add(conflict)
    await session.flush()

    blockers = await gate_blockers(session, req_a)
    assert any("conflict" in b for b in blockers)

    with pytest.raises(TransitionError):
        await transition_requirement(
            session, req_a, RequirementStatus.READY, actor="tester", reason="try"
        )


async def test_blocking_question_blocks_ready(session):
    """An unanswered (DRAFT/SENT) clarification question affecting the req blocks READY."""
    project = await _make_project(session)
    req = await _make_requirement(session, project, readiness=Readiness.READY)

    question = ClarificationQuestion(
        project_id=project.id,
        text="Which trash retention period applies?",
        lang="en",
        affects=[str(req.id)],
        status=QuestionStatus.SENT,
    )
    session.add(question)
    await session.flush()

    blockers = await gate_blockers(session, req)
    assert any("clarification question" in b for b in blockers)

    with pytest.raises(TransitionError):
        await transition_requirement(
            session, req, RequirementStatus.READY, actor="tester", reason="try"
        )


async def test_successful_transition_writes_event(session):
    """readiness READY + no blockers → transition succeeds and an Event is recorded."""
    from sqlalchemy import select

    project = await _make_project(session)
    req = await _make_requirement(
        session, project, status=RequirementStatus.DRAFT, readiness=Readiness.READY
    )

    assert await gate_blockers(session, req) == []

    await transition_requirement(
        session, req, RequirementStatus.READY, actor="tester", reason="ready to build"
    )
    assert req.status == RequirementStatus.READY

    events = (
        await session.execute(select(Event).where(Event.entity_id == req.id))
    ).scalars().all()
    assert len(events) == 1
    assert events[0].action == "status_transition"
    assert events[0].payload["to"] == str(RequirementStatus.READY)


async def test_illegal_transition_raises(session):
    """A transition not in the table raises TransitionError (before any gate check)."""
    project = await _make_project(session)
    req = await _make_requirement(
        session, project, status=RequirementStatus.DRAFT, readiness=Readiness.READY
    )

    with pytest.raises(TransitionError):
        # DRAFT -> IN_PROGRESS is not a legal edge.
        await transition_requirement(
            session, req, RequirementStatus.IN_PROGRESS, actor="tester", reason="nope"
        )
