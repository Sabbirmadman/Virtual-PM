"""Pydantic v2 API request/response DTOs (separate from ORM and LLM schemas).

All response models set ``from_attributes=True`` (via :class:`app.schemas.common.ORMModel`) so
they can be built directly from SQLAlchemy ORM instances.
"""
from __future__ import annotations

from app.schemas.common import ORMModel
from app.schemas.components import ComponentConsumerRead, ComponentRead
from app.schemas.conflicts import ConflictRead, ConflictResolve
from app.schemas.graph import GraphEdge, GraphNode, GraphSlice
from app.schemas.progress import (
    FeatureProgress,
    GoalProgress,
    ProgressRead,
)
from app.schemas.projects import ProjectCreate, ProjectRead
from app.schemas.questions import (
    ClarificationQuestionRead,
    QuestionAnswer,
    QuestionSend,
)
from app.schemas.requirements import (
    GateStatus,
    RequirementRead,
    RequirementUpdate,
    RequirementVersionRead,
)
from app.schemas.review import (
    BatchApproveOverride,
    BatchApproveRequest,
    BatchApproveResult,
    ChangeProposalRead,
    ProposalDecision,
    ProposalDecisionResult,
    ProposalReject,
)
from app.schemas.sources import SourceCreate, SourceRead

__all__ = [
    "ORMModel",
    # projects
    "ProjectCreate",
    "ProjectRead",
    # sources
    "SourceCreate",
    "SourceRead",
    # requirements
    "RequirementRead",
    "RequirementUpdate",
    "RequirementVersionRead",
    "GateStatus",
    # review
    "ChangeProposalRead",
    "ProposalDecision",
    "ProposalReject",
    "ProposalDecisionResult",
    "BatchApproveOverride",
    "BatchApproveRequest",
    "BatchApproveResult",
    # conflicts
    "ConflictRead",
    "ConflictResolve",
    # questions
    "ClarificationQuestionRead",
    "QuestionSend",
    "QuestionAnswer",
    # components
    "ComponentRead",
    "ComponentConsumerRead",
    # progress
    "ProgressRead",
    "GoalProgress",
    "FeatureProgress",
    # graph
    "GraphSlice",
    "GraphNode",
    "GraphEdge",
]
