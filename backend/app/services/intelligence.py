"""Post-approval (baseline) intelligence orchestration.

The requirement-level intelligence passes (quality/readiness, conflict, shared
component, intent, clarify, graph) can only operate on real ``Requirement`` rows — and
those exist only after a human approves a ``ChangeProposal``. So they run *here*, after
approval, over the project's current agreed baseline, rather than during
``process_source`` (where no Requirement exists yet).

``run_baseline_intelligence`` is the single entry point. It is:

* **resilient** — each pass is isolated; one failing pass does not abort the rest;
* **idempotent-ish** — passes dedupe by natural key so re-running does not duplicate
  conflicts/questions/components/findings/links/goals/features;
* **offline-correct** — every external dependency (LLM, embeddings) degrades gracefully.

Before the comparison passes run it (1) backfills missing ``Requirement.embedding`` so
conflict/shared-component have vectors to compare, and (2) tags Goal/Feature structure
from each requirement's source extraction hints so progress/intent have real structure.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.models import (
    Extraction,
    Feature,
    Goal,
    Project,
    ProjectIntent,
    Requirement,
)
from app.models.enums import RequirementStatus
from app.pipeline import _llm
from app.pipeline.intelligence import (
    detect_conflicts,
    detect_shared_components,
    draft_clarifications,
    lint_quality,
    rebuild_graph,
    synthesize_intent,
)

logger = logging.getLogger(__name__)

__all__ = ["run_baseline_intelligence", "backfill_requirement_embeddings", "tag_goals_features"]


async def backfill_requirement_embeddings(session, project_id: uuid.UUID | str) -> int:
    """Fill ``Requirement.embedding`` for any baseline requirement missing one.

    Conflict (D3) and shared-component (D4) compare requirement vectors, so a freshly
    approved requirement needs an embedding before those passes run. Idempotent: only
    requirements lacking an embedding are (re)embedded. Returns the count embedded.
    """
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
            )
        )
    ).scalars().all()

    pending = [r for r in reqs if r.embedding is None]
    if not pending:
        return 0

    texts = [(r.current_text or r.title or "") for r in pending]
    vectors = await _llm.embed_texts(texts)
    if not vectors or len(vectors) != len(pending):
        logger.info(
            "backfill_requirement_embeddings: embeddings unavailable for project %s",
            project_id,
        )
        return 0

    for req, vec in zip(pending, vectors):
        req.embedding = vec
    await session.flush()
    return len(pending)


async def _ensure_intent(session, project_id: uuid.UUID | str) -> ProjectIntent:
    """Get-or-create the project's ProjectIntent (goals hang off it)."""
    intent = (
        await session.execute(
            select(ProjectIntent).where(ProjectIntent.project_id == project_id)
        )
    ).scalars().first()
    if intent is None:
        intent = ProjectIntent(project_id=project_id)
        session.add(intent)
        await session.flush()
    return intent


async def tag_goals_features(session, project_id: uuid.UUID | str) -> int:
    """Create Goal/Feature structure and set ``requirement.feature_id`` from extraction hints.

    For each requirement that has no feature yet, read its source ``Extraction``'s
    ``goal_hint`` / ``feature_hint`` and get-or-create a Goal (by title under the project
    intent) and a Feature (by title under that goal). Get-or-create keeps this idempotent —
    re-running reuses existing Goal/Feature rows by title. Returns the number of requirements
    newly tagged with a feature.
    """
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
                Requirement.feature_id.is_(None),
            )
        )
    ).scalars().all()
    if not reqs:
        return 0

    intent = await _ensure_intent(session, project_id)

    # Existing goals/features by (lowercased) title for get-or-create.
    goals = (
        await session.execute(select(Goal).where(Goal.project_id == project_id))
    ).scalars().all()
    features = (
        await session.execute(select(Feature).where(Feature.project_id == project_id))
    ).scalars().all()
    goal_by_title = {(g.title or "").strip().lower(): g for g in goals}
    feature_by_title = {(f.title or "").strip().lower(): f for f in features}

    tagged = 0
    for req in reqs:
        # Pull hints from the most informative source extraction tied to this requirement.
        ext = (
            await session.execute(
                select(Extraction).where(
                    Extraction.project_id == project_id,
                    Extraction.requirement_id == req.id,
                )
            )
        ).scalars().first()

        goal_title = (getattr(ext, "goal_hint", None) or "").strip() or "General"
        feature_title = (getattr(ext, "feature_hint", None) or "").strip() or goal_title

        gkey = goal_title.lower()
        goal = goal_by_title.get(gkey)
        if goal is None:
            goal = Goal(
                project_id=project_id,
                intent_id=intent.id,
                title=goal_title[:512],
            )
            session.add(goal)
            await session.flush()
            goal_by_title[gkey] = goal

        fkey = feature_title.lower()
        feature = feature_by_title.get(fkey)
        if feature is None:
            feature = Feature(
                project_id=project_id,
                goal_id=goal.id,
                title=feature_title[:512],
            )
            session.add(feature)
            await session.flush()
            feature_by_title[fkey] = feature
        elif feature.goal_id is None:
            feature.goal_id = goal.id

        req.feature_id = feature.id
        tagged += 1

    await session.flush()
    return tagged


async def run_baseline_intelligence(session, project_id: uuid.UUID | str) -> dict:
    """Run the requirement-level intelligence passes over a project's agreed baseline.

    Order matters: embeddings + goal/feature structure are prepared first; then
    quality/readiness, conflict, shared-component, intent, clarify, and finally the graph
    rebuild over the links shared-component created. Each pass is isolated so one failure
    does not abort the others. Returns a per-pass status summary.
    """
    project = await session.get(Project, project_id)
    if project is None:
        logger.warning("run_baseline_intelligence: no Project with id=%s", project_id)
        return {"project_id": str(project_id), "skipped": "no project"}

    passes = [
        ("embeddings", backfill_requirement_embeddings),
        ("goals_features", tag_goals_features),
        ("quality", lint_quality),
        ("conflict", detect_conflicts),
        ("shared_component", detect_shared_components),
        ("intent", synthesize_intent),
        ("clarify", draft_clarifications),
        ("graph", rebuild_graph),
    ]

    summary: dict[str, str] = {}
    for name, fn in passes:
        try:
            await fn(session, project_id)
            summary[name] = "ok"
        except Exception:  # keep the baseline run resilient pass-to-pass
            logger.exception(
                "baseline intelligence pass %s failed for project %s", name, project_id
            )
            summary[name] = "error"

    return {"project_id": str(project_id), "passes": summary}
