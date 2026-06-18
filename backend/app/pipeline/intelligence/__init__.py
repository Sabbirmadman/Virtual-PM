"""[D] Intelligence passes (D1-D6) + graph build [G].

Each pass takes ``(session, project_id)`` and PROPOSES (writes ChangeProposal /
QualityFinding / Conflict / Component+links / ProjectIntent / ClarificationQuestion
or cluster tags) — never commits a baseline change.
"""
from __future__ import annotations

from app.pipeline.intelligence.change import detect_changes
from app.pipeline.intelligence.clarify import draft_clarifications
from app.pipeline.intelligence.conflict import detect_conflicts
from app.pipeline.intelligence.graph import rebuild_graph
from app.pipeline.intelligence.intent import synthesize_intent
from app.pipeline.intelligence.quality import lint_proposals, lint_quality
from app.pipeline.intelligence.shared_component import detect_shared_components

__all__ = [
    "detect_changes",
    "lint_proposals",
    "lint_quality",
    "detect_conflicts",
    "detect_shared_components",
    "synthesize_intent",
    "draft_clarifications",
    "rebuild_graph",
]
