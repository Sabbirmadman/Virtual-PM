"""[G] Graph build — cluster the RequirementLink graph.

Builds a NetworkX graph from ``RequirementLink`` edges (and existing ``ClusterTag``
context), runs Leiden community detection via ``graspologic.partition.leiden`` when
importable, else falls back to NetworkX ``louvain_communities``. The resulting
community assignment is written back as ``ClusterTag`` rows on the
``component`` dimension (the link graph is primarily component/feature reuse).

Both graspologic and the heavier NetworkX algorithms are guarded so this runs even
when only base NetworkX (or nothing) is installed.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.models import ClusterTag, RequirementLink
from app.models.enums import ClusterDimension, LinkTargetType

logger = logging.getLogger(__name__)


def _leiden_communities(graph) -> dict:
    """Return {node: community_id}. Try graspologic Leiden, else NetworkX Louvain."""
    # graspologic Leiden (preferred).
    try:
        from graspologic.partition import leiden  # type: ignore

        # graspologic.leiden wants an undirected, weighted edge list / graph.
        return leiden(graph, trials=1)
    except Exception as exc:
        logger.debug("graspologic Leiden unavailable (%s); trying NetworkX Louvain", exc)

    try:
        import networkx as nx  # type: ignore

        communities = nx.community.louvain_communities(graph, seed=42)
        mapping: dict = {}
        for cid, members in enumerate(communities):
            for node in members:
                mapping[node] = cid
        return mapping
    except Exception as exc:
        logger.debug("NetworkX Louvain unavailable (%s); using connected components", exc)

    # Last resort: connected components as communities.
    try:
        import networkx as nx  # type: ignore

        mapping = {}
        for cid, comp in enumerate(nx.connected_components(graph)):
            for node in comp:
                mapping[node] = cid
        return mapping
    except Exception:
        return {}


async def rebuild_graph(session, project_id: uuid.UUID | str) -> dict:
    """Rebuild cluster assignments for a project. Returns {requirement_id: community}.

    Writes/replaces ``component``-dimension ClusterTag rows so the UI can slice the
    corpus by detected community. Idempotent: clears the prior component tags first.
    """
    links = (
        await session.execute(
            select(RequirementLink).where(RequirementLink.project_id == project_id)
        )
    ).scalars().all()

    try:
        import networkx as nx  # type: ignore
    except Exception:
        logger.info("NetworkX not installed; skipping graph rebuild for %s", project_id)
        return {}

    graph = nx.Graph()
    for link in links:
        src = str(link.from_req_id)
        graph.add_node(src)
        # Requirement->Requirement edges connect two requirements directly;
        # Requirement->Component/Feature edges connect requirements *through* the target.
        tgt = f"{link.target_type}:{link.target_id}"
        if link.target_type == LinkTargetType.REQUIREMENT:
            tgt = str(link.target_id)
        graph.add_node(tgt)
        graph.add_edge(src, tgt)

    if graph.number_of_nodes() == 0:
        return {}

    communities = _leiden_communities(graph)

    # Map only requirement nodes (UUID strings, not "component:..."/"feature:...").
    req_assignments: dict[str, int] = {}
    for node, comm in communities.items():
        node_str = str(node)
        if ":" in node_str:
            continue
        try:
            uuid.UUID(node_str)
        except (ValueError, AttributeError):
            continue
        req_assignments[node_str] = int(comm) if isinstance(comm, int) else hash(comm) & 0xFFFF

    # Replace existing component-dimension cluster tags for this project.
    existing = (
        await session.execute(
            select(ClusterTag).where(
                ClusterTag.project_id == project_id,
                ClusterTag.dimension == ClusterDimension.COMPONENT,
            )
        )
    ).scalars().all()
    for tag in existing:
        await session.delete(tag)
    await session.flush()

    for req_id, comm in req_assignments.items():
        session.add(
            ClusterTag(
                project_id=project_id,
                requirement_id=uuid.UUID(req_id),
                dimension=ClusterDimension.COMPONENT,
                value=f"cluster-{comm}",
            )
        )
    await session.flush()

    return req_assignments
