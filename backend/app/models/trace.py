"""Traceability links to code artifacts and the append-only audit Event log."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import TraceTargetType

if TYPE_CHECKING:  # pragma: no cover
    from app.models.requirement import Requirement


class TraceLink(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "trace_link"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirement.id"), nullable=False, index=True
    )
    target_type: Mapped[TraceTargetType] = mapped_column(
        Enum(TraceTargetType, native_enum=False, length=16), nullable=False
    )
    target_ref: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    requirement: Mapped["Requirement"] = relationship()


class Event(UUIDMixin, TimestampMixin, Base):
    """Append-only audit log row. One per significant state change."""

    __tablename__ = "event"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    actor: Mapped[str | None] = mapped_column(String(255), nullable=True)
