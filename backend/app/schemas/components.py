"""Component DTOs."""
from __future__ import annotations

import uuid
from datetime import datetime

from app.models.enums import ComponentKind
from app.schemas.common import ORMModel


class ComponentRead(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    kind: ComponentKind
    name: str
    canonical_description: str | None = None
    owner_feature_id: uuid.UUID | None = None
    is_shared: bool
    created_at: datetime


class ComponentConsumerRead(ORMModel):
    """A requirement that consumes a component (via RequirementLink uses/shares)."""

    requirement_id: uuid.UUID
    req_key: str
    title: str
    relation: str
