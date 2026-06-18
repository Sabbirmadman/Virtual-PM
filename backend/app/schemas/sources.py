"""Source DTOs."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import SourceType
from app.schemas.common import ORMModel


class SourceCreate(BaseModel):
    type: SourceType
    channel: str | None = Field(default="upload", max_length=64)
    original_uri: str | None = Field(
        default=None,
        max_length=1024,
        description="Blob pointer / URI to the preserved original artifact.",
    )
    parsed_text: str | None = Field(
        default=None,
        description="Raw text content (used directly when no parse step is needed).",
    )
    lang: str | None = Field(default=None, max_length=16)


class SourceRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    type: SourceType
    channel: str | None = None
    original_uri: str | None = None
    parsed_text: str | None = None
    lang: str | None = None
    received_at: datetime | None = None
    status: str
    created_at: datetime
