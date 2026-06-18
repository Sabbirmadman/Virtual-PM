"""ORM models for the Virtual PM data layer.

Every model is re-exported here so that ``from app.models import Requirement`` works and
so Alembic's ``Base.metadata`` sees every table when ``app.models`` is imported.
"""
from __future__ import annotations

from app.models.core import (
    DirectionEvent,
    Feature,
    Goal,
    Project,
    ProjectIntent,
)
from app.models.graph import ClusterTag, Component, RequirementLink
from app.models.requirement import Requirement, RequirementVersion
from app.models.review import (
    ChangeProposal,
    ClarificationQuestion,
    Conflict,
    QualityFinding,
)
from app.models.source import Extraction, Source
from app.models.trace import Event, TraceLink

__all__ = [
    # core
    "Project",
    "ProjectIntent",
    "Goal",
    "Feature",
    "DirectionEvent",
    # source
    "Source",
    "Extraction",
    # requirement
    "Requirement",
    "RequirementVersion",
    # graph
    "Component",
    "RequirementLink",
    "ClusterTag",
    # review
    "ChangeProposal",
    "QualityFinding",
    "Conflict",
    "ClarificationQuestion",
    # trace
    "TraceLink",
    "Event",
]
