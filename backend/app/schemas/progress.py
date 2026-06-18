"""Progress / roll-up DTOs.

These mirror the framework-free dict/list shapes produced by ``app.services.progress`` so
the API can validate and document them. The MCP layer imports the service functions directly.
"""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class FeatureProgress(BaseModel):
    feature_id: uuid.UUID
    title: str
    total: int
    done: int
    pct: float


class GoalProgress(BaseModel):
    goal_id: uuid.UUID
    title: str
    pct: float
    features: list[FeatureProgress] = Field(default_factory=list)


class ProgressRead(BaseModel):
    project_id: uuid.UUID
    pct: float
    total_requirements: int
    done_requirements: int
    goals: list[GoalProgress] = Field(default_factory=list)
