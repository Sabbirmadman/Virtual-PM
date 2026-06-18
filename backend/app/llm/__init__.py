"""Provider-agnostic LLM layer for the Virtual PM backend.

Re-exports the client, config factory, embedding helpers, and the pipeline
response schemas. All call sites degrade gracefully offline (deterministic stubs
for LLM calls, hash-based embeddings) so dev runs without external services.
"""
from __future__ import annotations

from app.llm.client import LLMClient, LLMConfig, get_llm_client
from app.llm.embeddings import embed_text, embed_texts
from app.llm.schemas import (
    ChangeVerdict,
    ClarificationDraft,
    ComponentMention,
    ComponentMentions,
    ConflictVerdict,
    ExtractedRequirement,
    ExtractionResult,
    IntentSummary,
    QualityFindingItem,
    QualityReport,
)

__all__ = [
    # client
    "LLMClient",
    "LLMConfig",
    "get_llm_client",
    # embeddings
    "embed_texts",
    "embed_text",
    # schemas
    "ExtractedRequirement",
    "ExtractionResult",
    "ChangeVerdict",
    "QualityReport",
    "QualityFindingItem",
    "ConflictVerdict",
    "ComponentMention",
    "ComponentMentions",
    "IntentSummary",
    "ClarificationDraft",
]
