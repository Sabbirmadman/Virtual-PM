"""Graph-slice service: build a cluster slice from RequirementLink edges + ClusterTag cache.

Reads cached ``ClusterTag`` cluster assignments for the requested dimension if present; if no
cache exists for that dimension the slice is returned with raw nodes/edges and ``cached=False``.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ClusterTag, Requirement, RequirementLink
from app.models.enums import ClusterDimension


async def graph_slice(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    dimension: str | None = None,
) -> dict:
    """Return ``{project_id, dimension, cached, nodes, edges}`` for the project's graph.

    ``nodes`` are requirements (id/label/cluster); ``edges`` are RequirementLink rows. When a
    ``dimension`` is given and matching ClusterTags exist, each node carries its cluster value.
    """
    requirements = list(
        (
            await session.execute(
                select(Requirement)
                .where(Requirement.project_id == project_id)
                .order_by(Requirement.req_key)
            )
        )
        .scalars()
        .all()
    )

    # Build the cluster lookup from the cache (ClusterTag) for the requested dimension.
    cluster_by_req: dict[uuid.UUID, str] = {}
    cached = False
    dim = _coerce_dimension(dimension)
    if dim is not None:
        tags = (
            await session.execute(
                select(ClusterTag.requirement_id, ClusterTag.value).where(
                    ClusterTag.project_id == project_id,
                    ClusterTag.dimension == dim,
                )
            )
        ).all()
        if tags:
            cached = True
            for req_id, value in tags:
                cluster_by_req[req_id] = value

    nodes = [
        {
            "id": str(req.id),
            "label": req.req_key,
            "type": "requirement",
            "cluster": cluster_by_req.get(req.id),
        }
        for req in requirements
    ]

    links = list(
        (
            await session.execute(
                select(RequirementLink).where(RequirementLink.project_id == project_id)
            )
        )
        .scalars()
        .all()
    )
    edges = [
        {
            "source": str(link.from_req_id),
            "target": str(link.target_id),
            "relation": str(link.relation),
            "target_type": str(link.target_type),
        }
        for link in links
    ]

    return {
        "project_id": project_id,
        "dimension": dimension,
        "cached": cached,
        "nodes": nodes,
        "edges": edges,
    }


def _coerce_dimension(dimension: str | None) -> ClusterDimension | None:
    if dimension is None:
        return None
    try:
        return ClusterDimension(dimension)
    except ValueError:
        return None
