"""Conflict DTOs."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import ConflictStatus
from app.schemas.common import ORMModel


class ConflictRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    req_a_id: uuid.UUID
    req_b_id: uuid.UUID
    type: str | None = None
    explanation: str | None = None
    similarity: float | None = None
    status: ConflictStatus
    created_at: datetime


class ConflictResolve(BaseModel):
    actor: str | None = None
    reason: str | None = None
