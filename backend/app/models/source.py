"""Source artifacts and the raw Extraction candidates pulled from them."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import SourceType

if TYPE_CHECKING:  # pragma: no cover
    from app.models.requirement import Requirement


class Source(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "source"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    type: Mapped[SourceType] = mapped_column(
        Enum(SourceType, native_enum=False, length=32), nullable=False
    )
    channel: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Blob pointer (e.g. object-store key / URI) to the preserved original.
    original_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    parsed_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    lang: Mapped[str | None] = mapped_column(String(16), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")

    extractions: Mapped[list["Extraction"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )


class Extraction(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "extraction"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id"), nullable=False, index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source.id"), nullable=False, index=True
    )
    # {page, start, end, quote}
    source_span: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ears_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_story: Mapped[str | None] = mapped_column(Text, nullable=True)
    acceptance_criteria: Mapped[list | None] = mapped_column(JSON, nullable=True)
    goal_hint: Mapped[str | None] = mapped_column(String(512), nullable=True)
    feature_hint: Mapped[str | None] = mapped_column(String(512), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embeddings_dim), nullable=True
    )
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirement.id"), nullable=True, index=True
    )

    source: Mapped["Source"] = relationship(back_populates="extractions")
    requirement: Mapped["Requirement | None"] = relationship(
        back_populates="extractions"
    )
