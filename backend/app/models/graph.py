"""Graph-structure models: shared Components, the M:N RequirementLink edges, ClusterTags."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import (
    ClusterDimension,
    ComponentKind,
    LinkRelation,
    LinkTargetType,
)

if TYPE_CHECKING:  # pragma: no cover
    from app.models.core import Feature


class Component(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "component"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    kind: Mapped[ComponentKind] = mapped_column(
        Enum(ComponentKind, native_enum=False, length=16), nullable=False
    )
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    canonical_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_feature_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("feature.id"), nullable=True, index=True
    )
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embeddings_dim), nullable=True
    )

    owner_feature: Mapped["Feature | None"] = relationship()


class RequirementLink(UUIDMixin, TimestampMixin, Base):
    """A uniform M:N edge from a Requirement to a Feature / Component / Requirement."""

    __tablename__ = "requirement_link"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    from_req_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    target_type: Mapped[LinkTargetType] = mapped_column(
        Enum(LinkTargetType, native_enum=False, length=16), nullable=False
    )
    # Polymorphic by target_type — no FK constraint (resolved against feature/component/requirement).
    target_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    relation: Mapped[LinkRelation] = mapped_column(
        Enum(LinkRelation, native_enum=False, length=16), nullable=False
    )


class ClusterTag(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "cluster_tag"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    dimension: Mapped[ClusterDimension] = mapped_column(
        Enum(ClusterDimension, native_enum=False, length=32), nullable=False
    )
    value: Mapped[str] = mapped_column(String(512), nullable=False)
