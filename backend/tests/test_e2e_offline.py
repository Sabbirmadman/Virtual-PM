"""End-to-end offline smoke test of the core vertical.

Exercises the real modules — pipeline (ingest -> extract -> intelligence) and the review service
(batch approval -> immutable RequirementVersion) — entirely offline (no LLM key, no embeddings
service, no Redis), relying on the layers' built-in fallbacks. Proves the "AI proposes, human
commits" loop end to end.
"""
from __future__ import annotations

import uuid

import pytest

from app.models import ChangeProposal, Project, Requirement, RequirementVersion, Source
from app.models.enums import ProposalStatus, SourceType


@pytest.mark.asyncio
async def test_propose_then_commit(session):
    # --- a tenant project ---
    project = Project(
        name="Demo",
        slug=f"demo-{uuid.uuid4().hex[:8]}",
        llm_provider="openai",
        llm_model="gpt-5-mini",
        canonical_lang="en",
        default_output_lang="en",
    )
    session.add(project)
    await session.flush()

    # --- a client source carrying a couple of requirement-ish sentences ---
    text = (
        "The system shall allow a user to reset their password via email. "
        "The profile page must display the user's last purchase. "
        "The purchase list must also show the user's last purchase."
    )
    source = Source(
        project_id=project.id,
        type=SourceType.TXT,
        channel="upload",
        original_uri=text,
        parsed_text=text,
        status="pending",
    )
    session.add(source)
    await session.flush()

    # --- run the real pipeline (offline fallbacks) ---
    from app.pipeline import process_source

    await process_source(session, source.id)
    await session.flush()

    # extraction produced candidate proposals; nothing was auto-committed
    proposals = (await session.execute(_select(ChangeProposal, project.id))).scalars().all()
    assert proposals, "pipeline should propose at least one change"
    assert all(p.status == ProposalStatus.PENDING for p in proposals), "pipeline must not auto-commit"
    assert not (await session.execute(_select(Requirement, project.id))).scalars().all()

    # --- human commits: approve the batch ---
    from app.services.review import batch_approve

    batch_id = proposals[0].batch_id
    assert batch_id is not None
    await batch_approve(session, project.id, batch_id=batch_id, overrides=[], reviewer="tester")
    await session.flush()

    # approving NEW proposals creates Requirements + immutable versions
    reqs = (await session.execute(_select(Requirement, project.id))).scalars().all()
    assert reqs, "approval should create requirements"
    assert all(r.req_key.startswith("REQ-") for r in reqs)
    versions = (await session.execute(_select(RequirementVersion, project.id))).scalars().all()
    assert versions, "approval should write an immutable RequirementVersion"
    assert all(r.current_version_id is not None for r in reqs)


def _select(model, project_id):
    from sqlalchemy import select

    return select(model).where(model.project_id == project_id)
