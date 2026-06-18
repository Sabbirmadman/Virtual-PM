"""Reusable progress / roll-up computation.

Framework-free: every function takes only an ``AsyncSession`` + ids and returns plain
dicts/lists, so the MCP layer (Agent E) can import and reuse them without pulling in FastAPI.

Completion heuristic:
  * feature pct = done requirements / total requirements attached to the feature
  * goal pct    = average of its features' pct
  * project pct = average of its goals' pct (falls back to overall requirement ratio if a
                  project has no goals)

A requirement counts as "done" when its status is ``RequirementStatus.DONE``. Requirements with
status ``REMOVED`` are excluded from totals.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Feature, Goal, Requirement
from app.models.enums import RequirementStatus


def _pct(done: int, total: int) -> float:
    return round((done / total) * 100.0, 2) if total else 0.0


async def _feature_counts(
    session: AsyncSession, project_id: uuid.UUID
) -> dict[uuid.UUID, tuple[int, int]]:
    """Map feature_id -> (total, done) over non-removed requirements attached via feature_id."""
    stmt = select(Requirement.feature_id, Requirement.status).where(
        Requirement.project_id == project_id,
        Requirement.status != RequirementStatus.REMOVED,
        Requirement.feature_id.is_not(None),
    )
    counts: dict[uuid.UUID, list[int]] = {}
    for feature_id, status in (await session.execute(stmt)).all():
        bucket = counts.setdefault(feature_id, [0, 0])
        bucket[0] += 1
        if status == RequirementStatus.DONE:
            bucket[1] += 1
    return {fid: (t, d) for fid, (t, d) in counts.items()}


async def goal_progress(session: AsyncSession, project_id: uuid.UUID) -> list[dict]:
    """Per-goal roll-up with nested feature progress.

    Returns a list of ``{goal_id, title, pct, features: [{feature_id, title, total, done, pct}]}``.
    """
    feature_counts = await _feature_counts(session, project_id)

    goals = list(
        (
            await session.execute(
                select(Goal)
                .where(Goal.project_id == project_id)
                .order_by(Goal.priority.desc(), Goal.title)
            )
        )
        .scalars()
        .all()
    )
    features = list(
        (
            await session.execute(
                select(Feature)
                .where(Feature.project_id == project_id)
                .order_by(Feature.title)
            )
        )
        .scalars()
        .all()
    )

    features_by_goal: dict[uuid.UUID | None, list[Feature]] = {}
    for feat in features:
        features_by_goal.setdefault(feat.goal_id, []).append(feat)

    result: list[dict] = []
    for goal in goals:
        feat_entries: list[dict] = []
        for feat in features_by_goal.get(goal.id, []):
            total, done = feature_counts.get(feat.id, (0, 0))
            feat_entries.append(
                {
                    "feature_id": feat.id,
                    "title": feat.title,
                    "total": total,
                    "done": done,
                    "pct": _pct(done, total),
                }
            )
        goal_pct = (
            round(sum(f["pct"] for f in feat_entries) / len(feat_entries), 2)
            if feat_entries
            else 0.0
        )
        result.append(
            {
                "goal_id": goal.id,
                "title": goal.title,
                "pct": goal_pct,
                "features": feat_entries,
            }
        )
    return result


async def project_progress(session: AsyncSession, project_id: uuid.UUID) -> dict:
    """Whole-project roll-up.

    Returns ``{project_id, pct, total_requirements, done_requirements, goals: [...]}``.
    Project pct is the average of goal pcts; if there are no goals it falls back to the overall
    done/total requirement ratio.
    """
    goals = await goal_progress(session, project_id)

    # Overall requirement totals (non-removed).
    stmt = select(Requirement.status).where(
        Requirement.project_id == project_id,
        Requirement.status != RequirementStatus.REMOVED,
    )
    statuses = [s for (s,) in (await session.execute(stmt)).all()]
    total = len(statuses)
    done = sum(1 for s in statuses if s == RequirementStatus.DONE)

    if goals:
        project_pct = round(sum(g["pct"] for g in goals) / len(goals), 2)
    else:
        project_pct = _pct(done, total)

    return {
        "project_id": project_id,
        "pct": project_pct,
        "total_requirements": total,
        "done_requirements": done,
        "goals": goals,
    }
