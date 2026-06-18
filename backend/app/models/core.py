"""Core domain models: Project + intent/goal/feature hierarchy and direction events."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import FeatureStatus, GoalStatus

if TYPE_CHECKING:  # pragma: no cover
    from app.models.source import Source


class Project(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "project"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    llm_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    canonical_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    default_output_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="en")

    intents: Mapped[list["ProjectIntent"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectIntent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "project_intent"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    vision_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_direction: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    project: Mapped["Project"] = relationship(back_populates="intents")
    goals: Mapped[list["Goal"]] = relationship(
        back_populates="intent", cascade="all, delete-orphan"
    )
    direction_events: Mapped[list["DirectionEvent"]] = relationship(
        back_populates="intent", cascade="all, delete-orphan"
    )


class Goal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "goal"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    intent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_intent.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[GoalStatus] = mapped_column(
        Enum(GoalStatus, native_enum=False, length=32),
        nullable=False,
        default=GoalStatus.PROPOSED,
    )
    # JSON list of source ids that evidence this goal.
    source_evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    intent: Mapped["ProjectIntent | None"] = relationship(back_populates="goals")
    features: Mapped[list["Feature"]] = relationship(
        back_populates="goal", cascade="all, delete-orphan"
    )


class Feature(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "feature"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("goal.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[FeatureStatus] = mapped_column(
        Enum(FeatureStatus, native_enum=False, length=32),
        nullable=False,
        default=FeatureStatus.PROPOSED,
    )
    pct_complete: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    goal: Mapped["Goal | None"] = relationship(back_populates="features")


class DirectionEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "direction_event"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    intent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_intent.id"), nullable=True, index=True
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source.id"), nullable=True, index=True
    )
    prev_direction: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_direction: Mapped[str | None] = mapped_column(Text, nullable=True)

    intent: Mapped["ProjectIntent | None"] = relationship(back_populates="direction_events")
    trigger_source: Mapped["Source | None"] = relationship()
