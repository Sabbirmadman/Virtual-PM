"""Pydantic v2 response models the pipeline asks the LLM to populate.

Every field has a sensible default so the offline stub in ``app.llm.client`` can
construct a minimal-but-valid instance by introspecting the model fields. Keep
field types simple (str / float / bool / list / nested-simple-model) — Instructor
maps these cleanly onto OpenAI Structured Outputs and Anthropic tool-use, and the
stub can fill them deterministically.

Vocabularies (kind/readiness/etc.) are kept as plain ``str`` with a Literal hint
for documentation rather than importing the ORM enums, so this module imports
standalone (no SQLAlchemy/DB dependency) — required by the build contract.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Extraction (prose -> structured requirement)
# ---------------------------------------------------------------------------


class ExtractedRequirement(BaseModel):
    """One requirement extracted from a chunk of source text."""

    raw_text: str = Field(default="", description="The requirement as originally phrased.")
    ears_text: str = Field(
        default="", description="The requirement rewritten in EARS syntax."
    )
    user_story: str = Field(
        default="", description="As a <role>, I want <goal>, so that <benefit>."
    )
    acceptance_criteria: list[str] = Field(
        default_factory=list, description="Testable acceptance criteria."
    )
    goal_hint: str = Field(default="", description="Best-guess parent goal title.")
    feature_hint: str = Field(default="", description="Best-guess parent feature title.")
    confidence: float = Field(
        default=0.0, ge=0.0, le=1.0, description="Extractor confidence 0..1."
    )
    source_quote: str = Field(
        default="", description="Verbatim span supporting this requirement."
    )


class ExtractionResult(BaseModel):
    """Container for all requirements extracted from one chunk/source."""

    requirements: list[ExtractedRequirement] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Change detection (D1)
# ---------------------------------------------------------------------------


class ChangeVerdict(BaseModel):
    """Whether an incoming requirement is new/changed/unchanged/removed vs baseline."""

    kind: Literal["new", "changed", "unchanged", "removed"] = Field(default="unchanged")
    rationale: str = Field(default="")
    before: str = Field(default="")
    after: str = Field(default="")


# ---------------------------------------------------------------------------
# Quality / readiness lint (D2)
# ---------------------------------------------------------------------------


class QualityFindingItem(BaseModel):
    """A single quality issue against a requirement."""

    rule: str = Field(default="")
    severity: Literal["info", "low", "medium", "high"] = Field(default="info")
    span: str = Field(default="")
    suggestion: str = Field(default="")


class QualityReport(BaseModel):
    """Readiness verdict + findings for a requirement."""

    readiness: Literal["ready", "needs_detail", "vague"] = Field(default="needs_detail")
    findings: list[QualityFindingItem] = Field(default_factory=list)
    score: float = Field(default=0.0, ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Conflict adjudication (D3)
# ---------------------------------------------------------------------------


class ConflictVerdict(BaseModel):
    """Whether two candidate requirements actually conflict."""

    is_conflict: bool = Field(default=False)
    type: str = Field(default="")
    explanation: str = Field(default="")


# ---------------------------------------------------------------------------
# Shared-component co-reference (D4)
# ---------------------------------------------------------------------------


class ComponentMention(BaseModel):
    """A component referenced by a requirement."""

    name: str = Field(default="")
    kind: Literal["data", "ui", "logic", "api"] = Field(default="logic")
    description: str = Field(default="")


class ComponentMentions(BaseModel):
    """Wrapper for all component mentions in a requirement."""

    mentions: list[ComponentMention] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Intent / direction synthesis (D5)
# ---------------------------------------------------------------------------


class IntentSummary(BaseModel):
    """Project vision + current direction synthesis."""

    vision_summary: str = Field(default="")
    current_direction: str = Field(default="")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    shifted: bool = Field(default=False)


# ---------------------------------------------------------------------------
# Clarification drafting (D6)
# ---------------------------------------------------------------------------


class ClarificationDraft(BaseModel):
    """Drafted clarification questions for the human reviewer."""

    questions: list[str] = Field(default_factory=list)
    lang: str = Field(default="en")


__all__ = [
    "ExtractedRequirement",
    "ExtractionResult",
    "ChangeVerdict",
    "QualityFindingItem",
    "QualityReport",
    "ConflictVerdict",
    "ComponentMention",
    "ComponentMentions",
    "IntentSummary",
    "ClarificationDraft",
]
