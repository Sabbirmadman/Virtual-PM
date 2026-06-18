"""Virtual PM processing pipeline (Agent D).

Stages: [A] ingest -> [C] extract -> [D] intelligence passes (D1-D6) -> [G] graph.
Every stage is async, takes a session + ids, and PROPOSES (writes proposals /
findings / conflicts / questions) rather than committing baseline changes. All
external dependencies (LLM, embeddings, Docling, graspologic) degrade gracefully so
a smoke run works fully offline.
"""
from __future__ import annotations

import logging
import uuid

from app.pipeline.extract import extract_requirements
from app.pipeline.ingest import ingest_source
from app.pipeline.intelligence import (
    detect_changes,
    detect_conflicts,
    detect_shared_components,
    draft_clarifications,
    lint_proposals,
    lint_quality,
    rebuild_graph,
    synthesize_intent,
)

logger = logging.getLogger(__name__)

__all__ = [
    "ingest_source",
    "extract_requirements",
    "detect_changes",
    "lint_proposals",
    "lint_quality",
    "detect_conflicts",
    "detect_shared_components",
    "synthesize_intent",
    "draft_clarifications",
    "rebuild_graph",
    "run_preapproval_intelligence",
    "run_intelligence",
    "process_source",
]


async def run_preapproval_intelligence(session, project_id: uuid.UUID | str) -> None:
    """Pre-approval passes that operate on Extractions/Proposals (no Requirement yet).

    Only the passes that have something to chew on *before* a human approves anything:

    * **D1 change detection** — buckets new extractions vs the baseline → ChangeProposals.
    * **quality lint on each extraction** — stashes a readiness hint onto each proposal's
      ``diff`` (``diff["quality"]``) so the reviewer sees readiness without a Requirement.

    The requirement-level passes (conflict / shared-component / intent / clarify / graph)
    are NOT run here — they need real Requirements and run post-approval via
    ``app.services.intelligence.run_baseline_intelligence``. Each pass is isolated.
    """
    passes = [
        ("change", detect_changes),
        ("quality_proposals", lint_proposals),
    ]
    for name, fn in passes:
        try:
            await fn(session, project_id)
        except Exception:  # keep the pipeline resilient pass-to-pass
            logger.exception("pre-approval pass %s failed for project %s", name, project_id)


async def run_intelligence(session, project_id: uuid.UUID | str) -> None:
    """Run the full intelligence sweep (pre-approval + requirement-level) for a project.

    Kept as a convenience/back-compat entry point (e.g. the ``run_intelligence`` SAQ task
    and manual re-runs): it chains the pre-approval passes and then the post-approval
    baseline passes. Each underlying pass is independently isolated.
    """
    from app.services.intelligence import run_baseline_intelligence

    await run_preapproval_intelligence(session, project_id)
    await run_baseline_intelligence(session, project_id)


async def process_source(session, source_id: uuid.UUID | str) -> None:
    """End-to-end PRE-APPROVAL flow: ingest -> extract -> change detection + quality hint.

    This is what the API enqueues for an uploaded source. It deliberately stops at the
    pre-approval boundary: it proposes changes and attaches a readiness hint, but does NOT
    run the requirement-level passes (conflict/shared-component/intent/clarify/graph) —
    those have nothing to operate on until a human approves proposals into Requirements,
    and are triggered post-approval by ``run_baseline_intelligence``.
    """
    from app.models import Source

    await ingest_source(session, source_id)
    await extract_requirements(session, source_id)

    source = await session.get(Source, source_id)
    if source is None:
        logger.warning("process_source: no Source with id=%s", source_id)
        return
    await run_preapproval_intelligence(session, source.project_id)
