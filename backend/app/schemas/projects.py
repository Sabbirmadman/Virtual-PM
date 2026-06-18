"""Project DTOs (tenant roots)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: str | None = Field(
        default=None,
        max_length=255,
        description="URL-safe identifier; derived from name if omitted.",
    )
    llm_provider: str | None = None
    llm_model: str | None = None
    canonical_lang: str = "en"
    default_output_lang: str = "en"


class ProjectRead(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    llm_provider: str | None = None
    llm_model: str | None = None
    canonical_lang: str
    default_output_lang: str
    created_at: datetime
