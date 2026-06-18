"""Requirement DTOs."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Readiness, RequirementStatus
from app.schemas.common import ORMModel


class RequirementRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    req_key: str
    parent_req_id: uuid.UUID | None = None
    title: str
    current_text: str | None = None
    source_lang: str | None = None
    canonical_lang: str
    text_by_lang: dict = Field(default_factory=dict)
    status: RequirementStatus
    readiness: Readiness
    feature_id: uuid.UUID | None = None
    current_version_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class RequirementUpdate(BaseModel):
    """Editable requirement fields. ``status`` changes route through the state machine
    (with gate enforcement); the rest are direct edits."""

    title: str | None = Field(default=None, max_length=512)
    current_text: str | None = None
    feature_id: uuid.UUID | None = None
    readiness: Readiness | None = None
    status: RequirementStatus | None = None
    reason: str | None = Field(
        default=None,
        description="Audit reason recorded with a status transition.",
    )


class RequirementVersionRead(ORMModel):
    id: uuid.UUID
    requirement_id: uuid.UUID
    text: str | None = None
    author: str
    reason: str | None = None
    supersedes_id: uuid.UUID | None = None
    created_at: datetime


class GateStatus(BaseModel):
    """Whether a requirement may enter a gated status, and why not."""

    clear: bool
    blockers: list[str] = Field(default_factory=list)
