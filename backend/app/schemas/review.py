"""Review-queue DTOs: change proposals + approve/edit/reject + batch approval."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChangeKind, ProposalStatus
from app.schemas.common import ORMModel


class ChangeProposalRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    requirement_id: uuid.UUID | None = None
    kind: ChangeKind
    before: str | None = None
    after: str | None = None
    evidence: list = Field(default_factory=list)
    diff: dict | None = None
    status: ProposalStatus
    reviewer: str | None = None
    decided_at: datetime | None = None
    batch_id: uuid.UUID | None = None
    created_at: datetime


class ProposalDecision(BaseModel):
    """Approve or edit a single proposal. Provide ``after_override`` to commit edited text."""

    reviewer: str | None = None
    after_override: str | None = Field(
        default=None,
        description="If set, the requirement version is written with this text (an EDIT).",
    )
    reason: str | None = None


class ProposalReject(BaseModel):
    reviewer: str | None = None
    reason: str | None = None


class BatchApproveOverride(BaseModel):
    """Per-proposal override inside a batch approval."""

    proposal_id: uuid.UUID
    after_override: str | None = None
    reject: bool = Field(
        default=False, description="If true, this proposal is rejected rather than approved."
    )


class BatchApproveRequest(BaseModel):
    batch_id: uuid.UUID
    reviewer: str | None = None
    reason: str | None = None
    overrides: list[BatchApproveOverride] = Field(default_factory=list)


class ProposalDecisionResult(ORMModel):
    """The outcome of approving/editing a proposal."""

    proposal: ChangeProposalRead
    requirement_id: uuid.UUID | None = None
    version_id: uuid.UUID | None = None


class BatchApproveResult(BaseModel):
    batch_id: uuid.UUID
    approved: int
    rejected: int
    results: list[ProposalDecisionResult] = Field(default_factory=list)
