"""Proposals router (review queue + batch approve), nested under a project."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404, http_409
from app.db.session import get_session
from app.models.enums import ProposalStatus
from app.schemas.review import (
    BatchApproveRequest,
    BatchApproveResult,
    ChangeProposalRead,
    ProposalDecision,
    ProposalDecisionResult,
    ProposalReject,
)
from app.services import review as review_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/proposals", tags=["proposals"])


@router.get("", response_model=list[ChangeProposalRead])
async def list_proposals(
    project_id: uuid.UUID,
    status: ProposalStatus | None = Query(default=None),
    batch_id: uuid.UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[ChangeProposalRead]:
    proposals = await review_service.list_proposals(
        session, project_id, status=status, batch_id=batch_id
    )
    return [ChangeProposalRead.model_validate(p) for p in proposals]


@router.get("/{proposal_id}", response_model=ChangeProposalRead)
async def get_proposal(
    project_id: uuid.UUID,
    proposal_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ChangeProposalRead:
    try:
        proposal = await review_service.get_proposal(session, project_id, proposal_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return ChangeProposalRead.model_validate(proposal)


@router.post("/{proposal_id}/approve", response_model=ProposalDecisionResult)
async def approve_proposal(
    project_id: uuid.UUID,
    proposal_id: uuid.UUID,
    data: ProposalDecision,
    session: AsyncSession = Depends(get_session),
) -> ProposalDecisionResult:
    try:
        outcome = await review_service.approve_proposal(
            session,
            project_id,
            proposal_id,
            after_override=data.after_override,
            reviewer=data.reviewer,
            reason=data.reason,
        )
    except NotFoundError as exc:
        raise http_404(exc)
    except ValueError as exc:
        raise http_409(exc)
    return ProposalDecisionResult(
        proposal=ChangeProposalRead.model_validate(outcome.proposal),
        requirement_id=outcome.requirement_id,
        version_id=outcome.version_id,
    )


@router.post("/{proposal_id}/reject", response_model=ChangeProposalRead)
async def reject_proposal(
    project_id: uuid.UUID,
    proposal_id: uuid.UUID,
    data: ProposalReject,
    session: AsyncSession = Depends(get_session),
) -> ChangeProposalRead:
    try:
        proposal = await review_service.reject_proposal(
            session, project_id, proposal_id, reviewer=data.reviewer, reason=data.reason
        )
    except NotFoundError as exc:
        raise http_404(exc)
    except ValueError as exc:
        raise http_409(exc)
    return ChangeProposalRead.model_validate(proposal)


@router.post("/batch-approve", response_model=BatchApproveResult)
async def batch_approve(
    project_id: uuid.UUID,
    data: BatchApproveRequest,
    session: AsyncSession = Depends(get_session),
) -> BatchApproveResult:
    summary = await review_service.batch_approve(
        session,
        project_id,
        data.batch_id,
        overrides=data.overrides,
        reviewer=data.reviewer,
        reason=data.reason,
    )
    return BatchApproveResult(
        batch_id=summary["batch_id"],
        approved=summary["approved"],
        rejected=summary["rejected"],
        results=[
            ProposalDecisionResult(
                proposal=ChangeProposalRead.model_validate(o.proposal),
                requirement_id=o.requirement_id,
                version_id=o.version_id,
            )
            for o in summary["results"]
        ],
    )
