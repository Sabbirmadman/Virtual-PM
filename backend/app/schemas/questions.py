"""ClarificationQuestion DTOs."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import QuestionStatus
from app.schemas.common import ORMModel


class ClarificationQuestionRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    text: str
    lang: str | None = None
    affects: list = Field(default_factory=list)
    status: QuestionStatus
    answer_source_id: uuid.UUID | None = None
    created_at: datetime


class QuestionSend(BaseModel):
    actor: str | None = None


class QuestionAnswer(BaseModel):
    answer_source_id: uuid.UUID | None = None
    actor: str | None = None
