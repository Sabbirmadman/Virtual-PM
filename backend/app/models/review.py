"""Review-queue models: ChangeProposal, QualityFinding, Conflict, ClarificationQuestion."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import (
    ChangeKind,
    ConflictStatus,
    ProposalStatus,
    QuestionStatus,
    Severity,
)

if TYPE_CHECKING:  # pragma: no cover
    from app.models.requirement import Requirement
    from app.models.source import Source


class ChangeProposal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "change_proposal"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirement.id"), nullable=True, index=True
    )
    kind: Mapped[ChangeKind] = mapped_column(
        Enum(ChangeKind, native_enum=False, length=16), nullable=False
    )
    before: Mapped[str | None] = mapped_column(Text, nullable=True)
    after: Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON list of extraction ids backing the proposal.
    evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    diff: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, native_enum=False, length=16),
        nullable=False,
        default=ProposalStatus.PENDING,
    )
    reviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)

    requirement: Mapped["Requirement | None"] = relationship()


class QualityFinding(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "quality_finding"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    rule: Mapped[str] = mapped_column(String(128), nullable=False)
    severity: Mapped[Severity] = mapped_column(
        Enum(Severity, native_enum=False, length=16), nullable=False
    )
    span: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)

    requirement: Mapped["Requirement"] = relationship()


class Conflict(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "conflict"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    req_a_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    req_b_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[ConflictStatus] = mapped_column(
        Enum(ConflictStatus, native_enum=False, length=16),
        nullable=False,
        default=ConflictStatus.OPEN,
    )

    req_a: Mapped["Requirement"] = relationship(foreign_keys=[req_a_id])
    req_b: Mapped["Requirement"] = relationship(foreign_keys=[req_b_id])


class ClarificationQuestion(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "clarification_question"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    lang: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # JSON list of requirement ids this question affects.
    affects: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[QuestionStatus] = mapped_column(
        Enum(QuestionStatus, native_enum=False, length=16),
        nullable=False,
        default=QuestionStatus.DRAFT,
    )
    answer_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source.id"), nullable=True, index=True
    )

    answer_source: Mapped["Source | None"] = relationship()
