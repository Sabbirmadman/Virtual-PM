"""Shared base classes and small reusable schema fragments for the API DTOs."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Base for response DTOs that read from SQLAlchemy ORM objects."""

    model_config = ConfigDict(from_attributes=True)
