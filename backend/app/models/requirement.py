"""Requirement (the living record) and its immutable version chain."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Portable JSON that maps to JSONB on PostgreSQL and plain JSON elsewhere (e.g. SQLite in tests).
_JSONB = JSON().with_variant(JSONB(), "postgresql")

from app.core.config import settings
from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import Readiness, RequirementStatus, VersionAuthor

if TYPE_CHECKING:  # pragma: no cover
    from app.models.source import Extraction


class Requirement(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "requirement"
    __table_args__ = (
        UniqueConstraint("project_id", "req_key", name="uq_requirement_project_id_req_key"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    req_key: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_req_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirement.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    current_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_lang: Mapped[str | None] = mapped_column(String(16), nullable=True)
    canonical_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    # lang -> text
    text_by_lang: Mapped[dict] = mapped_column(_JSONB, nullable=False, default=dict)
    status: Mapped[RequirementStatus] = mapped_column(
        Enum(RequirementStatus, native_enum=False, length=32),
        nullable=False,
        default=RequirementStatus.DRAFT,
    )
    readiness: Mapped[Readiness] = mapped_column(
        Enum(Readiness, native_enum=False, length=32),
        nullable=False,
        default=Readiness.UNKNOWN,
    )
    feature_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("feature.id"), nullable=True, index=True
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirement_version.id", use_alter=True), nullable=True
    )
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embeddings_dim), nullable=True
    )

    parent: Mapped["Requirement | None"] = relationship(
        remote_side="Requirement.id", foreign_keys=[parent_req_id]
    )
    versions: Mapped[list["RequirementVersion"]] = relationship(
        back_populates="requirement",
        cascade="all, delete-orphan",
        foreign_keys="RequirementVersion.requirement_id",
    )
    current_version: Mapped["RequirementVersion | None"] = relationship(
        foreign_keys=[current_version_id], post_update=True
    )
    extractions: Mapped[list["Extraction"]] = relationship(
        back_populates="requirement"
    )


class RequirementVersion(UUIDMixin, TimestampMixin, Base):
    """Immutable snapshot of a requirement's text. Never updated after creation."""

    __tablename__ = "requirement_version"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[VersionAuthor] = mapped_column(
        Enum(VersionAuthor, native_enum=False, length=16), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirement_version.id"), nullable=True
    )

    requirement: Mapped["Requirement"] = relationship(
        back_populates="versions", foreign_keys=[requirement_id]
    )
    supersedes: Mapped["RequirementVersion | None"] = relationship(
        remote_side="RequirementVersion.id", foreign_keys=[supersedes_id]
    )
