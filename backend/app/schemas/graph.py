"""Graph-slice DTOs for the graph viz endpoint."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    id: str
    label: str
    type: str = "requirement"
    cluster: str | None = Field(
        default=None, description="Cluster value for the requested dimension, if cached."
    )


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    target_type: str


class GraphSlice(BaseModel):
    project_id: uuid.UUID
    dimension: str | None = None
    cached: bool = Field(
        default=False,
        description="True if cluster assignments (ClusterTag) were available for this dimension.",
    )
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
