"""Canonical enumerations shared across models, schemas, services, and the MCP layer.

These string values are the single source of truth for status/kind vocabularies and are
persisted to Postgres. Do not rename values without a migration.
"""
from __future__ import annotations

import enum


class StrEnum(str, enum.Enum):
    """str-valued enum that serializes to its value."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class SourceType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    HTML = "html"
    TXT = "txt"
    MD = "md"
    IMAGE = "image"
    TRANSCRIPT = "transcript"


class RequirementStatus(StrEnum):
    DRAFT = "draft"
    NEEDS_DETAIL = "needs_detail"
    VAGUE = "vague"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    REMOVED = "removed"


class Readiness(StrEnum):
    UNKNOWN = "unknown"
    READY = "ready"
    NEEDS_DETAIL = "needs_detail"
    VAGUE = "vague"


class GoalStatus(StrEnum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    DONE = "done"
    DROPPED = "dropped"


class FeatureStatus(StrEnum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    DONE = "done"
    DROPPED = "dropped"


class ComponentKind(StrEnum):
    DATA = "data"
    UI = "ui"
    LOGIC = "logic"
    API = "api"


class LinkTargetType(StrEnum):
    FEATURE = "feature"
    COMPONENT = "component"
    REQUIREMENT = "requirement"


class LinkRelation(StrEnum):
    IMPLEMENTS = "implements"
    USES = "uses"
    SHARES = "shares"
    DEPENDS_ON = "depends_on"
    DUPLICATES = "duplicates"


class ClusterDimension(StrEnum):
    GOAL = "goal"
    FEATURE = "feature"
    DATA_ENTITY = "data_entity"
    SCREEN = "screen"
    COMPONENT = "component"
    SOURCE = "source"


class ChangeKind(StrEnum):
    NEW = "new"
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    REMOVED = "removed"


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EDITED = "edited"
    REJECTED = "rejected"


class ConflictStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class QuestionStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    ANSWERED = "answered"


class VersionAuthor(StrEnum):
    AI = "ai"
    HUMAN = "human"


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TraceTargetType(StrEnum):
    COMMIT = "commit"
    TEST = "test"
    FILE = "file"
    ISSUE = "issue"


# Requirement state-machine transition table (see app/state/machine.py and docs/data-model.md).
# Maps a current status to the set of statuses it may transition to.
REQUIREMENT_TRANSITIONS: dict[RequirementStatus, set[RequirementStatus]] = {
    RequirementStatus.DRAFT: {
        RequirementStatus.READY,
        RequirementStatus.NEEDS_DETAIL,
        RequirementStatus.VAGUE,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.NEEDS_DETAIL: {
        RequirementStatus.READY,
        RequirementStatus.VAGUE,
        RequirementStatus.DRAFT,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.VAGUE: {
        RequirementStatus.READY,
        RequirementStatus.NEEDS_DETAIL,
        RequirementStatus.DRAFT,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.READY: {
        RequirementStatus.IN_PROGRESS,
        RequirementStatus.NEEDS_DETAIL,
        RequirementStatus.VAGUE,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.IN_PROGRESS: {
        RequirementStatus.DONE,
        RequirementStatus.READY,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.DONE: {
        RequirementStatus.IN_PROGRESS,
        RequirementStatus.REMOVED,
    },
    RequirementStatus.REMOVED: set(),
}

# Statuses that require the readiness/conflict gate to be satisfied before entering.
GATED_STATUSES: set[RequirementStatus] = {
    RequirementStatus.READY,
    RequirementStatus.IN_PROGRESS,
}
