"""Review-queue service: list proposals, approve/edit/reject single, and batch-approve.

Approving a proposal writes an **immutable** ``RequirementVersion`` and updates the requirement's
``current_version_id`` + ``current_text``. For a NEW proposal it creates the ``Requirement`` first,
generating a ``req_key`` like ``REQ-{n}`` (n = per-project count + 1). Rejecting marks the proposal
rejected. Every decision writes an ``Event``.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChangeProposal, Requirement, RequirementVersion
from app.models.enums import (
    ChangeKind,
    ProposalStatus,
    RequirementStatus,
    VersionAuthor,
)
from app.services.common import NotFoundError, fetch_scoped, record_event, utcnow

logger = logging.getLogger(__name__)


async def _trigger_baseline_intelligence(
    session: AsyncSession, project_id: uuid.UUID
) -> None:
    """Kick off the post-approval requirement-level intelligence sweep.

    Approving proposals creates the Requirements the requirement-level passes need; this
    runs them over the now-updated baseline. Best-effort: prefer enqueuing onto the worker
    queue, fall back to running inline (in this session) when no queue is available, and
    NEVER let a failure here break the approval that already committed.
    """
    try:
        from app.workers.queue import queue
    except Exception as exc:  # pragma: no cover - worker layer optional
        queue = None
        logger.debug("worker queue unavailable (%s)", exc)

    if queue is not None:
        try:
            await queue.enqueue(
                "run_baseline_intelligence",
                project_id=str(project_id),
                timeout=600,
                retries=1,
            )
            return
        except Exception as exc:  # pragma: no cover - depends on redis
            logger.warning(
                "enqueue run_baseline_intelligence failed (%s); running inline", exc
            )

    # Inline fallback — run in the current session and commit, isolated from approval.
    try:
        from app.services.intelligence import run_baseline_intelligence

        await run_baseline_intelligence(session, project_id)
        await session.commit()
    except Exception:
        logger.exception(
            "inline baseline intelligence failed for project %s", project_id
        )
        await session.rollback()


@dataclass
class DecisionOutcome:
    proposal: ChangeProposal
    requirement_id: uuid.UUID | None
    version_id: uuid.UUID | None


# --------------------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------------------
async def list_proposals(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    status: ProposalStatus | None = None,
    batch_id: uuid.UUID | None = None,
) -> list[ChangeProposal]:
    stmt = select(ChangeProposal).where(ChangeProposal.project_id == project_id)
    if status is not None:
        stmt = stmt.where(ChangeProposal.status == status)
    if batch_id is not None:
        stmt = stmt.where(ChangeProposal.batch_id == batch_id)
    stmt = stmt.order_by(ChangeProposal.created_at)
    return list((await session.execute(stmt)).scalars().all())


async def get_proposal(
    session: AsyncSession, project_id: uuid.UUID, proposal_id: uuid.UUID
) -> ChangeProposal:
    return await fetch_scoped(session, ChangeProposal, project_id, proposal_id)


# --------------------------------------------------------------------------------------
# req_key generation
# --------------------------------------------------------------------------------------
async def _next_req_key(session: AsyncSession, project_id: uuid.UUID) -> str:
    count = (
        await session.execute(
            select(func.count())
            .select_from(Requirement)
            .where(Requirement.project_id == project_id)
        )
    ).scalar_one()
    return f"REQ-{int(count) + 1}"


# --------------------------------------------------------------------------------------
# Commit a proposal -> immutable RequirementVersion + requirement head update
# --------------------------------------------------------------------------------------
async def _commit_proposal(
    session: AsyncSession,
    proposal: ChangeProposal,
    *,
    after_override: str | None,
    reviewer: str | None,
    reason: str | None,
    edited: bool,
) -> DecisionOutcome:
    """Materialize an approved/edited proposal into a new immutable version.

    For NEW proposals (no ``requirement_id``) the Requirement is created with a generated
    ``req_key``. The supplied ``after_override`` (if any) is the committed text and marks the
    proposal as EDITED.
    """
    text = after_override if after_override is not None else proposal.after
    author = VersionAuthor.HUMAN if edited else VersionAuthor.AI
    commit_reason = reason or ("edited via review queue" if edited else "approved via review queue")

    requirement: Requirement | None = None
    if proposal.requirement_id is not None:
        requirement = await session.get(Requirement, proposal.requirement_id)
        if requirement is None or requirement.project_id != proposal.project_id:
            raise NotFoundError(
                f"requirement {proposal.requirement_id} for proposal {proposal.id} not found"
            )

    if requirement is None:
        # NEW requirement.
        req_key = await _next_req_key(session, proposal.project_id)
        requirement = Requirement(
            project_id=proposal.project_id,
            req_key=req_key,
            title=(text or "").strip().split("\n", 1)[0][:512] or req_key,
            current_text=text,
            status=RequirementStatus.DRAFT,
        )
        session.add(requirement)
        await session.flush()
        if proposal.requirement_id is None:
            proposal.requirement_id = requirement.id

    if proposal.kind == ChangeKind.REMOVED:
        # A removal proposal still records an immutable version capturing the prior text,
        # then flags the requirement removed. Status change is recorded as an event (the
        # state machine allows REMOVED from any non-terminal status).
        version = _write_version(
            session, requirement, text=text, author=author, reason=commit_reason
        )
        await session.flush()
        requirement.current_version_id = version.id
        # Removal is terminal — set status directly is disallowed; use a dedicated event.
        requirement.status = RequirementStatus.REMOVED
        record_event(
            session,
            project_id=proposal.project_id,
            entity_type="requirement",
            entity_id=requirement.id,
            action="status_transition",
            payload={"to": str(RequirementStatus.REMOVED), "reason": commit_reason},
            actor=reviewer or "api",
        )
    else:
        version = _write_version(
            session, requirement, text=text, author=author, reason=commit_reason
        )
        await session.flush()
        requirement.current_version_id = version.id
        requirement.current_text = text

    proposal.status = ProposalStatus.EDITED if edited else ProposalStatus.APPROVED
    proposal.reviewer = reviewer
    proposal.decided_at = utcnow()

    record_event(
        session,
        project_id=proposal.project_id,
        entity_type="change_proposal",
        entity_id=proposal.id,
        action="decided",
        payload={
            "decision": str(proposal.status),
            "kind": str(proposal.kind),
            "requirement_id": str(requirement.id),
            "version_id": str(version.id),
        },
        actor=reviewer or "api",
    )

    return DecisionOutcome(
        proposal=proposal, requirement_id=requirement.id, version_id=version.id
    )


def _write_version(
    session: AsyncSession,
    requirement: Requirement,
    *,
    text: str | None,
    author: VersionAuthor,
    reason: str | None,
) -> RequirementVersion:
    version = RequirementVersion(
        project_id=requirement.project_id,
        requirement_id=requirement.id,
        text=text,
        author=author,
        reason=reason,
        supersedes_id=requirement.current_version_id,
    )
    session.add(version)
    return version


# --------------------------------------------------------------------------------------
# Public single-proposal operations
# --------------------------------------------------------------------------------------
async def approve_proposal(
    session: AsyncSession,
    project_id: uuid.UUID,
    proposal_id: uuid.UUID,
    *,
    after_override: str | None = None,
    reviewer: str | None = None,
    reason: str | None = None,
) -> DecisionOutcome:
    """Approve (or, if ``after_override`` is set, edit) a single proposal."""
    proposal = await fetch_scoped(session, ChangeProposal, project_id, proposal_id)
    _assert_pending(proposal)
    outcome = await _commit_proposal(
        session,
        proposal,
        after_override=after_override,
        reviewer=reviewer,
        reason=reason,
        edited=after_override is not None,
    )
    # Commit before returning so the new Requirement/Version are durable when the HTTP response is
    # sent — the caller often reads them back immediately, and get_session's teardown commit lands
    # after the response is dispatched (a read-your-writes race, pronounced on SQLite/WAL).
    await session.commit()
    # Approval created/updated Requirements — run the post-approval baseline sweep (defensive).
    await _trigger_baseline_intelligence(session, project_id)
    return outcome


async def reject_proposal(
    session: AsyncSession,
    project_id: uuid.UUID,
    proposal_id: uuid.UUID,
    *,
    reviewer: str | None = None,
    reason: str | None = None,
) -> ChangeProposal:
    proposal = await fetch_scoped(session, ChangeProposal, project_id, proposal_id)
    _assert_pending(proposal)
    proposal.status = ProposalStatus.REJECTED
    proposal.reviewer = reviewer
    proposal.decided_at = utcnow()
    record_event(
        session,
        project_id=project_id,
        entity_type="change_proposal",
        entity_id=proposal.id,
        action="decided",
        payload={"decision": "rejected", "reason": reason},
        actor=reviewer or "api",
    )
    await session.commit()
    return proposal


def _assert_pending(proposal: ChangeProposal) -> None:
    if proposal.status != ProposalStatus.PENDING:
        raise ValueError(
            f"proposal {proposal.id} already decided (status={proposal.status})"
        )


# --------------------------------------------------------------------------------------
# Batch approval (primary workflow)
# --------------------------------------------------------------------------------------
async def batch_approve(
    session: AsyncSession,
    project_id: uuid.UUID,
    batch_id: uuid.UUID,
    *,
    overrides: list | None = None,
    reviewer: str | None = None,
    reason: str | None = None,
) -> dict:
    """Approve every pending proposal in ``batch_id``, applying per-item overrides.

    ``overrides`` is a list of objects/dicts with ``proposal_id`` and optionally
    ``after_override`` (edited text) and ``reject`` (skip + reject this item). Returns a summary
    dict ``{"batch_id", "approved", "rejected", "results": [DecisionOutcome-shaped dicts]}``.
    """
    override_map: dict[uuid.UUID, dict] = {}
    for ov in overrides or []:
        pid = getattr(ov, "proposal_id", None) if not isinstance(ov, dict) else ov.get("proposal_id")
        if pid is None:
            continue
        if isinstance(ov, dict):
            override_map[uuid.UUID(str(pid))] = {
                "after_override": ov.get("after_override"),
                "reject": bool(ov.get("reject", False)),
            }
        else:
            override_map[uuid.UUID(str(pid))] = {
                "after_override": getattr(ov, "after_override", None),
                "reject": bool(getattr(ov, "reject", False)),
            }

    proposals = await list_proposals(
        session, project_id, status=ProposalStatus.PENDING, batch_id=batch_id
    )

    approved = 0
    rejected = 0
    results: list[DecisionOutcome] = []

    for proposal in proposals:
        ov = override_map.get(proposal.id, {})
        if ov.get("reject"):
            proposal.status = ProposalStatus.REJECTED
            proposal.reviewer = reviewer
            proposal.decided_at = utcnow()
            record_event(
                session,
                project_id=project_id,
                entity_type="change_proposal",
                entity_id=proposal.id,
                action="decided",
                payload={"decision": "rejected", "batch_id": str(batch_id)},
                actor=reviewer or "api",
            )
            rejected += 1
            continue

        after_override = ov.get("after_override")
        outcome = await _commit_proposal(
            session,
            proposal,
            after_override=after_override,
            reviewer=reviewer,
            reason=reason,
            edited=after_override is not None,
        )
        results.append(outcome)
        approved += 1

    # Durable before the response (see approve_proposal) — the review queue reloads right after.
    await session.commit()
    # If anything was approved, run the post-approval baseline sweep (defensive; never blocks).
    if approved:
        await _trigger_baseline_intelligence(session, project_id)
    return {
        "batch_id": batch_id,
        "approved": approved,
        "rejected": rejected,
        "results": results,
    }
