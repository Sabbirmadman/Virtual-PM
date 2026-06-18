"""D1 — Change detection (semantic diff vs baseline).

For each new Extraction without a Requirement, cosine-match its embedding against
the baseline Requirement embeddings:

* ``>= 0.95``  Unchanged  → no proposal
* ``0.7-0.95`` Changed    → LLM ChangeVerdict → ChangeProposal(kind=changed)
* ``< 0.7``    New        → ChangeProposal(kind=new)

Baseline Requirements with no matching extraction in this batch → Removed proposal.
All proposals from one run share a ``batch_id`` for batch approval. PROPOSE-only.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select

from app.models import ChangeProposal, Extraction, Project, Requirement
from app.models.enums import ChangeKind, ProposalStatus, RequirementStatus
from app.pipeline import _llm
from app.pipeline.intelligence._vectors import best_match

logger = logging.getLogger(__name__)

UNCHANGED_THRESHOLD = 0.95
CHANGED_THRESHOLD = 0.70

_CHANGE_SYSTEM = (
    "You compare a newly extracted requirement against an existing agreed requirement "
    "and decide whether it is unchanged, a change, new, or a removal. When it is a "
    "change, give a concise before/after and rationale."
)


async def detect_changes(session, project_id: uuid.UUID | str) -> list[ChangeProposal]:
    """Run change detection for a project. Returns the ChangeProposals created."""
    # New extractions not yet tied to a requirement.
    new_exts = (
        await session.execute(
            select(Extraction).where(
                Extraction.project_id == project_id,
                Extraction.requirement_id.is_(None),
            )
        )
    ).scalars().all()

    # Baseline requirements (exclude removed).
    baseline = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
            )
        )
    ).scalars().all()

    baseline_vecs = [(r.id, r.embedding) for r in baseline if r.embedding is not None]
    baseline_by_id = {r.id: r for r in baseline}

    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import ChangeVerdict
    except Exception:
        ChangeVerdict = None  # type: ignore

    batch_id = uuid.uuid4()
    proposals: list[ChangeProposal] = []
    matched_baseline_ids: set = set()

    for ext in new_exts:
        ext_text = ext.ears_text or ext.raw_text or ""
        if ext.embedding is None or not baseline_vecs:
            # No baseline (or no embedding) → treat as New.
            proposals.append(
                _make_proposal(
                    project_id, None, ChangeKind.NEW, None, ext_text, [str(ext.id)], batch_id
                )
            )
            continue

        match_id, sim = best_match(ext.embedding, baseline_vecs)
        if sim >= UNCHANGED_THRESHOLD:
            matched_baseline_ids.add(match_id)
            continue  # Unchanged — no proposal.
        if sim >= CHANGED_THRESHOLD:
            matched_baseline_ids.add(match_id)
            req = baseline_by_id.get(match_id)
            before = req.current_text if req else None
            after = ext_text
            if client is not None and ChangeVerdict is not None and req is not None:
                verdict = await _llm.call(
                    client,
                    "adjudicate",
                    _change_prompt(req.current_text or "", ext_text),
                    ChangeVerdict,
                    system=_CHANGE_SYSTEM,
                )
                if verdict is not None:
                    if verdict.kind == "unchanged":
                        continue
                    before = verdict.before or before
                    after = verdict.after or after
            proposals.append(
                _make_proposal(
                    project_id,
                    match_id,
                    ChangeKind.CHANGED,
                    before,
                    after,
                    [str(ext.id)],
                    batch_id,
                )
            )
        else:
            proposals.append(
                _make_proposal(
                    project_id, None, ChangeKind.NEW, None, ext_text, [str(ext.id)], batch_id
                )
            )

    # Removed: baseline requirements with embeddings that matched nothing this batch.
    if new_exts:  # only propose removals when we actually processed a batch
        for req in baseline:
            if req.embedding is None:
                continue
            if req.id in matched_baseline_ids:
                continue
            proposals.append(
                _make_proposal(
                    project_id,
                    req.id,
                    ChangeKind.REMOVED,
                    req.current_text,
                    None,
                    [],
                    batch_id,
                )
            )

    for p in proposals:
        session.add(p)
    await session.flush()
    return proposals


def _change_prompt(before: str, after: str) -> str:
    return (
        "EXISTING REQUIREMENT:\n"
        f"{before}\n\n"
        "NEW EXTRACTION:\n"
        f"{after}\n\n"
        "Decide if the new extraction changes the existing requirement."
    )


def _make_proposal(
    project_id, requirement_id, kind, before, after, evidence, batch_id
) -> ChangeProposal:
    diff = None
    if before is not None or after is not None:
        diff = {"before": before, "after": after}
    return ChangeProposal(
        project_id=project_id,
        requirement_id=requirement_id,
        kind=kind,
        before=before,
        after=after,
        evidence=list(evidence),
        diff=diff,
        status=ProposalStatus.PENDING,
        batch_id=batch_id,
    )
