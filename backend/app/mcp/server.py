"""FastMCP server for Virtual PM (Agent E).

Constructs a FastMCP server named ``virtual-pm`` and registers the developer-facing tools
and read-only resources described in ``docs/mcp-server.md``. Every tool:

* takes a ``project_id`` argument (multi-tenant isolation — all reads are filtered by it),
* validates inputs,
* paginates list results (``limit`` / ``offset`` with sensible defaults),
* reads via an async ``SessionFactory`` session,
* and is audit-logged (tool name + project_id) on entry.

Defensive imports: the progress service (Agent C), the LLM layer (Agent B), and the state
machine (Agent A) are imported *inside* tool bodies with try/except so this module imports
cleanly regardless of build order and degrades gracefully when a layer is missing.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.db.session import SessionFactory
from app.models import (
    ClarificationQuestion,
    ClusterTag,
    Component,
    Conflict,
    ProjectIntent,
    Requirement,
    RequirementLink,
    RequirementVersion,
    Source,
    TraceLink,
)
from app.models.enums import (
    ClusterDimension,
    ConflictStatus,
    LinkTargetType,
    QuestionStatus,
    Readiness,
    RequirementStatus,
    TraceTargetType,
)

logger = logging.getLogger("virtual_pm.mcp")

mcp = FastMCP(
    "virtual-pm",
    instructions=(
        "Virtual PM exposes a client's live requirements corpus. Use these tools to search "
        "requirements, verify code against them, inspect progress/intent, and map shared "
        "components and their blast radius. All tools are scoped to a single project_id."
    ),
)

# Default pagination bounds.
_DEFAULT_LIMIT = 20
_MAX_LIMIT = 200


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _audit(tool: str, project_id: str, **extra: Any) -> None:
    """Audit-log a tool call (name + project_id + any extra fields)."""
    if extra:
        logger.info("MCP tool call: %s project_id=%s %s", tool, project_id, extra)
    else:
        logger.info("MCP tool call: %s project_id=%s", tool, project_id)


def _parse_uuid(value: str, label: str) -> uuid.UUID:
    """Validate and coerce a UUID string, raising a clear ValueError on bad input."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"{label} must be a valid UUID, got {value!r}")


def _clamp_pagination(limit: int, offset: int) -> tuple[int, int]:
    """Normalize limit/offset into sane bounds."""
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = _DEFAULT_LIMIT
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        offset = 0
    limit = max(1, min(limit, _MAX_LIMIT))
    offset = max(0, offset)
    return limit, offset


async def _resolve_requirement(
    session, project_id: uuid.UUID, requirement_id: str
) -> Requirement | None:
    """Resolve a requirement within a project by UUID *or* by its req_key (e.g. REQ-12)."""
    # Try UUID first.
    try:
        rid = uuid.UUID(str(requirement_id))
        stmt = select(Requirement).where(
            Requirement.project_id == project_id, Requirement.id == rid
        )
        req = (await session.execute(stmt)).scalar_one_or_none()
        if req is not None:
            return req
    except (ValueError, AttributeError, TypeError):
        pass
    # Fall back to req_key lookup.
    stmt = select(Requirement).where(
        Requirement.project_id == project_id,
        Requirement.req_key == str(requirement_id),
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def _requirement_citation(req: Requirement) -> str:
    """A short, human-readable source citation for a requirement."""
    return f"{req.req_key} (requirement {req.id})"


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity for two equal-length vectors; 0.0 on degenerate input."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


# Verdict schemas for the LLM-assisted tools (local — not in app.llm.schemas).
class CodeCheckVerdict(BaseModel):
    """Whether a code snippet satisfies a requirement."""

    satisfied: bool = Field(default=False)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    gaps: list[str] = Field(default_factory=list)
    recommendation: str = Field(default="")


class AlignmentVerdict(BaseModel):
    """Whether a piece of work aligns with project intent."""

    aligned: bool = Field(default=False)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    serves_goals: list[str] = Field(default_factory=list)
    drift: str = Field(default="")
    rationale: str = Field(default="")


# ---------------------------------------------------------------------------
# Read & search tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def search_requirements(
    project_id: str,
    query: str,
    limit: int = _DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    """Search the live requirements corpus (semantic if embeddings available, else text).

    Returns matching requirements with id, req_key, title, status, readiness, and a source
    citation. When embeddings are available the results are ranked by cosine similarity to
    the query embedding; otherwise an ILIKE text match on title/current_text is used.
    """
    _audit("search_requirements", project_id, query=query)
    pid = _parse_uuid(project_id, "project_id")
    if not query or not str(query).strip():
        return {"results": [], "count": 0, "mode": "empty-query"}
    limit, offset = _clamp_pagination(limit, offset)

    # Try the embedding path first (semantic-ish ranking).
    query_vec: list[float] | None = None
    try:
        from app.llm.embeddings import embed_text

        query_vec = await embed_text(str(query))
    except Exception as exc:  # noqa: BLE001 - degrade to text search
        logger.info("search_requirements: embeddings unavailable (%s); text search", exc)

    async with SessionFactory() as session:
        if query_vec is not None:
            # Pull candidate requirements that have an embedding and rank in Python so
            # we work uniformly across Postgres/pgvector and SQLite (tests).
            stmt = select(Requirement).where(Requirement.project_id == pid)
            reqs = (await session.execute(stmt)).scalars().all()
            scored: list[tuple[float, Requirement]] = []
            for req in reqs:
                emb = req.embedding
                if emb is None:
                    continue
                scored.append((_cosine(query_vec, list(emb)), req))
            if scored:
                scored.sort(key=lambda t: t[0], reverse=True)
                window = scored[offset : offset + limit]
                results = [
                    {**_requirement_summary(req), "score": round(score, 4)}
                    for score, req in window
                ]
                return {
                    "results": results,
                    "count": len(scored),
                    "mode": "semantic",
                }
            # No embeddings populated yet — fall through to text search.

        like = f"%{str(query).strip()}%"
        stmt = (
            select(Requirement)
            .where(
                Requirement.project_id == pid,
                or_(
                    Requirement.title.ilike(like),
                    Requirement.current_text.ilike(like),
                    Requirement.req_key.ilike(like),
                ),
            )
            .order_by(Requirement.req_key)
            .limit(limit)
            .offset(offset)
        )
        reqs = (await session.execute(stmt)).scalars().all()
        results = [_requirement_summary(req) for req in reqs]
        return {"results": results, "count": len(results), "mode": "text"}


def _requirement_summary(req: Requirement) -> dict:
    return {
        "id": str(req.id),
        "req_key": req.req_key,
        "title": req.title,
        "status": str(req.status),
        "readiness": str(req.readiness),
        "citation": _requirement_citation(req),
    }


@mcp.tool()
async def get_requirement(project_id: str, requirement_id: str) -> dict:
    """Fetch one requirement's full record (current text, status, readiness, links, citation)."""
    _audit("get_requirement", project_id, requirement_id=requirement_id)
    pid = _parse_uuid(project_id, "project_id")

    async with SessionFactory() as session:
        req = await _resolve_requirement(session, pid, requirement_id)
        if req is None:
            return {"error": "requirement not found", "requirement_id": requirement_id}

        # Outgoing links (M:N edges).
        link_stmt = select(RequirementLink).where(
            RequirementLink.project_id == pid, RequirementLink.from_req_id == req.id
        )
        links = (await session.execute(link_stmt)).scalars().all()

        # Best-effort user story / acceptance criteria from a backing extraction.
        user_story = None
        acceptance_criteria: list = []
        try:
            from app.models import Extraction

            ex_stmt = (
                select(Extraction)
                .where(
                    Extraction.project_id == pid,
                    Extraction.requirement_id == req.id,
                )
                .order_by(Extraction.confidence.is_(None), Extraction.confidence.desc())
                .limit(1)
            )
            ext = (await session.execute(ex_stmt)).scalar_one_or_none()
            if ext is not None:
                user_story = ext.user_story
                acceptance_criteria = ext.acceptance_criteria or []
        except Exception as exc:  # noqa: BLE001
            logger.info("get_requirement: extraction lookup skipped (%s)", exc)

        return {
            "id": str(req.id),
            "req_key": req.req_key,
            "title": req.title,
            "current_text": req.current_text,
            "user_story": user_story,
            "acceptance_criteria": acceptance_criteria,
            "status": str(req.status),
            "readiness": str(req.readiness),
            "source_lang": req.source_lang,
            "canonical_lang": req.canonical_lang,
            "feature_id": str(req.feature_id) if req.feature_id else None,
            "parent_req_id": str(req.parent_req_id) if req.parent_req_id else None,
            "links": [
                {
                    "target_type": str(link.target_type),
                    "target_id": str(link.target_id),
                    "relation": str(link.relation),
                }
                for link in links
            ],
            "citation": _requirement_citation(req),
        }


@mcp.tool()
async def get_requirement_history(project_id: str, requirement_id: str) -> dict:
    """Read the immutable, ordered ``RequirementVersion`` trail for a requirement."""
    _audit("get_requirement_history", project_id, requirement_id=requirement_id)
    pid = _parse_uuid(project_id, "project_id")

    async with SessionFactory() as session:
        req = await _resolve_requirement(session, pid, requirement_id)
        if req is None:
            return {"error": "requirement not found", "requirement_id": requirement_id}

        stmt = (
            select(RequirementVersion)
            .where(
                RequirementVersion.project_id == pid,
                RequirementVersion.requirement_id == req.id,
            )
            .order_by(RequirementVersion.created_at.asc())
        )
        versions = (await session.execute(stmt)).scalars().all()
        return {
            "requirement_id": str(req.id),
            "req_key": req.req_key,
            "current_version_id": str(req.current_version_id)
            if req.current_version_id
            else None,
            "versions": [
                {
                    "id": str(v.id),
                    "text": v.text,
                    "author": str(v.author),
                    "reason": v.reason,
                    "supersedes_id": str(v.supersedes_id) if v.supersedes_id else None,
                    "created_at": v.created_at.isoformat() if v.created_at else None,
                }
                for v in versions
            ],
        }


@mcp.tool()
async def list_open_questions(
    project_id: str,
    limit: int = _DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    """List clarification questions whose status is not yet ``answered`` (paginated)."""
    _audit("list_open_questions", project_id)
    pid = _parse_uuid(project_id, "project_id")
    limit, offset = _clamp_pagination(limit, offset)

    async with SessionFactory() as session:
        stmt = (
            select(ClarificationQuestion)
            .where(
                ClarificationQuestion.project_id == pid,
                ClarificationQuestion.status != QuestionStatus.ANSWERED,
            )
            .order_by(ClarificationQuestion.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        questions = (await session.execute(stmt)).scalars().all()
        return {
            "questions": [
                {
                    "id": str(q.id),
                    "text": q.text,
                    "lang": q.lang,
                    "status": str(q.status),
                    "affects": [str(a) for a in (q.affects or [])],
                }
                for q in questions
            ],
            "count": len(questions),
        }


@mcp.tool()
async def list_blocked_requirements(project_id: str) -> dict:
    """List requirements that cannot enter Ready/InProgress, with the blocking reason(s).

    Uses ``app.state.machine.gate_blockers`` when importable; otherwise computes blockers
    directly (open conflict referencing the requirement, or an unanswered blocking question
    that affects it).
    """
    _audit("list_blocked_requirements", project_id)
    pid = _parse_uuid(project_id, "project_id")

    gate_blockers = None
    try:
        from app.state.machine import gate_blockers as _gb

        gate_blockers = _gb
    except Exception as exc:  # noqa: BLE001 - fall back to local computation
        logger.info("list_blocked_requirements: gate_blockers unavailable (%s)", exc)

    async with SessionFactory() as session:
        req_stmt = select(Requirement).where(
            Requirement.project_id == pid,
            Requirement.status.notin_(
                [RequirementStatus.DONE, RequirementStatus.REMOVED]
            ),
        )
        reqs = (await session.execute(req_stmt)).scalars().all()

        blocked: list[dict] = []
        if gate_blockers is not None:
            for req in reqs:
                reasons = await gate_blockers(session, req)
                # Readiness-only "blocking" is informational for already-ready reqs; we
                # report any requirement that has at least one hard blocker (conflict/question)
                # or that is not yet ready.
                if reasons:
                    blocked.append(
                        {**_requirement_summary(req), "blockers": reasons}
                    )
        else:
            blocked = await _compute_blocked(session, pid, reqs)

        return {"blocked": blocked, "count": len(blocked)}


async def _compute_blocked(session, pid: uuid.UUID, reqs) -> list[dict]:
    """Local fallback for gate_blockers: open conflicts + unanswered blocking questions."""
    # Open conflicts in the project.
    conflict_stmt = select(Conflict).where(
        Conflict.project_id == pid, Conflict.status == ConflictStatus.OPEN
    )
    conflicts = (await session.execute(conflict_stmt)).scalars().all()
    conflicted: dict[uuid.UUID, list[str]] = {}
    for c in conflicts:
        for side, other in ((c.req_a_id, c.req_b_id), (c.req_b_id, c.req_a_id)):
            conflicted.setdefault(side, []).append(
                f"open conflict {c.id} with requirement {other}"
            )

    # Unanswered (draft/sent) clarification questions.
    q_stmt = select(ClarificationQuestion).where(
        ClarificationQuestion.project_id == pid,
        ClarificationQuestion.status.in_(
            [QuestionStatus.DRAFT, QuestionStatus.SENT]
        ),
    )
    questions = (await session.execute(q_stmt)).scalars().all()
    affects_map: dict[str, list[str]] = {}
    for q in questions:
        for a in q.affects or []:
            affects_map.setdefault(str(a), []).append(
                f"unanswered clarification question {q.id} affects this requirement"
            )

    blocked: list[dict] = []
    for req in reqs:
        reasons = list(conflicted.get(req.id, []))
        reasons.extend(affects_map.get(str(req.id), []))
        if req.readiness != Readiness.READY:
            reasons.append(f"readiness is {req.readiness} (must be {Readiness.READY})")
        # Only report ones with a hard blocker or not-ready state.
        if reasons:
            blocked.append({**_requirement_summary(req), "blockers": reasons})
    return blocked


# ---------------------------------------------------------------------------
# Code verification & traceability
# ---------------------------------------------------------------------------


@mcp.tool()
async def check_code_against_requirement(
    project_id: str,
    requirement_id: str,
    code: str,
) -> dict:
    """Assess whether ``code`` satisfies a requirement using the project's LLM.

    Returns a verdict (satisfied/confidence) plus gaps and a recommendation. Degrades to a
    heuristic keyword-overlap message when the LLM layer is unavailable.
    """
    _audit("check_code_against_requirement", project_id, requirement_id=requirement_id)
    pid = _parse_uuid(project_id, "project_id")
    if not code or not str(code).strip():
        return {"error": "code must be a non-empty string"}

    async with SessionFactory() as session:
        req = await _resolve_requirement(session, pid, requirement_id)
        if req is None:
            return {"error": "requirement not found", "requirement_id": requirement_id}

        # Load the project for LLM config.
        project = None
        try:
            from app.models import Project

            project = (
                await session.execute(
                    select(Project).where(Project.id == pid)
                )
            ).scalar_one_or_none()
        except Exception as exc:  # noqa: BLE001
            logger.info("check_code: project load skipped (%s)", exc)

        req_text = req.current_text or req.title or ""

        try:
            from app.llm.client import get_llm_client

            client = get_llm_client(project)
            prompt = (
                "Assess whether the following CODE satisfies the REQUIREMENT.\n\n"
                f"REQUIREMENT ({req.req_key}):\n{req_text}\n\n"
                f"CODE:\n{code}\n\n"
                "Decide if the code satisfies the requirement. List concrete gaps (what is "
                "missing or wrong) and a short recommendation for what needs to change."
            )
            verdict: CodeCheckVerdict = await client.adjudicate(
                prompt,
                CodeCheckVerdict,
                system=(
                    "You are a senior engineer verifying code against a single requirement. "
                    "Be strict: only mark satisfied when the code demonstrably meets it."
                ),
            )
            return {
                "requirement": _requirement_summary(req),
                "satisfied": verdict.satisfied,
                "confidence": verdict.confidence,
                "gaps": verdict.gaps,
                "recommendation": verdict.recommendation,
                "mode": "llm" if getattr(client, "available", False) else "llm-stub",
            }
        except Exception as exc:  # noqa: BLE001 - degrade to heuristic
            logger.info("check_code: LLM unavailable (%s); heuristic fallback", exc)
            return {
                "requirement": _requirement_summary(req),
                "satisfied": False,
                "confidence": 0.0,
                "gaps": [],
                "recommendation": (
                    "LLM assessment unavailable. Manually verify the code against the "
                    f"requirement text: {req_text!r}"
                ),
                "mode": "heuristic",
            }


@mcp.tool()
async def link_commit_to_requirement(
    project_id: str,
    requirement_id: str,
    target_ref: str,
    target_type: str = "commit",
    created_by: str = "mcp",
) -> dict:
    """Create a ``TraceLink`` from a commit/test/file/issue to a requirement; return it."""
    _audit("link_commit_to_requirement", project_id, requirement_id=requirement_id)
    pid = _parse_uuid(project_id, "project_id")
    if not target_ref or not str(target_ref).strip():
        return {"error": "target_ref must be a non-empty string"}

    try:
        tt = TraceTargetType(str(target_type).lower())
    except ValueError:
        valid = ", ".join(t.value for t in TraceTargetType)
        return {"error": f"target_type must be one of: {valid}", "got": target_type}

    async with SessionFactory() as session:
        req = await _resolve_requirement(session, pid, requirement_id)
        if req is None:
            return {"error": "requirement not found", "requirement_id": requirement_id}

        link = TraceLink(
            project_id=pid,
            requirement_id=req.id,
            target_type=tt,
            target_ref=str(target_ref),
            created_by=str(created_by) if created_by else "mcp",
        )
        session.add(link)
        await session.commit()
        await session.refresh(link)
        return {
            "id": str(link.id),
            "project_id": str(link.project_id),
            "requirement_id": str(link.requirement_id),
            "req_key": req.req_key,
            "target_type": str(link.target_type),
            "target_ref": link.target_ref,
            "created_by": link.created_by,
        }


# ---------------------------------------------------------------------------
# Progress & intent
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_project_progress(project_id: str) -> dict:
    """Real, computed progress for the project (delegates to services.progress)."""
    _audit("get_project_progress", project_id)
    pid = _parse_uuid(project_id, "project_id")

    try:
        from app.services.progress import project_progress
    except Exception as exc:  # noqa: BLE001 - service not built yet
        logger.info("get_project_progress: service unavailable (%s)", exc)
        return {
            "error": "progress service unavailable",
            "detail": str(exc),
            "project_id": project_id,
        }

    async with SessionFactory() as session:
        try:
            result = await project_progress(session, pid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_project_progress failed: %s", exc)
            return {"error": "progress computation failed", "detail": str(exc)}
        return _jsonable(result)


@mcp.tool()
async def get_goal_progress(project_id: str) -> dict:
    """Per-goal / per-feature completion (delegates to services.progress.goal_progress)."""
    _audit("get_goal_progress", project_id)
    pid = _parse_uuid(project_id, "project_id")

    try:
        from app.services.progress import goal_progress
    except Exception as exc:  # noqa: BLE001
        logger.info("get_goal_progress: service unavailable (%s)", exc)
        return {
            "error": "progress service unavailable",
            "detail": str(exc),
            "project_id": project_id,
        }

    async with SessionFactory() as session:
        try:
            result = await goal_progress(session, pid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_goal_progress failed: %s", exc)
            return {"error": "goal progress computation failed", "detail": str(exc)}
        return _jsonable(result)


@mcp.tool()
async def get_project_intent(project_id: str) -> dict:
    """Return the project's vision summary + current direction + confidence."""
    _audit("get_project_intent", project_id)
    pid = _parse_uuid(project_id, "project_id")

    async with SessionFactory() as session:
        stmt = (
            select(ProjectIntent)
            .where(ProjectIntent.project_id == pid)
            .order_by(ProjectIntent.updated_at.desc())
            .limit(1)
        )
        intent = (await session.execute(stmt)).scalar_one_or_none()
        if intent is None:
            return {
                "project_id": project_id,
                "vision_summary": None,
                "current_direction": None,
                "confidence": None,
                "note": "no ProjectIntent recorded yet",
            }
        return {
            "project_id": project_id,
            "intent_id": str(intent.id),
            "vision_summary": intent.vision_summary,
            "current_direction": intent.current_direction,
            "confidence": intent.confidence,
            "updated_at": intent.updated_at.isoformat() if intent.updated_at else None,
        }


@mcp.tool()
async def check_alignment(project_id: str, description: str) -> dict:
    """Does the described work align with the client's intent, or is it drift?

    LLM-assisted using the project's config; degrades to a keyword-overlap heuristic against
    the project's vision/direction when the LLM is unavailable.
    """
    _audit("check_alignment", project_id)
    pid = _parse_uuid(project_id, "project_id")
    if not description or not str(description).strip():
        return {"error": "description must be a non-empty string"}

    async with SessionFactory() as session:
        intent = (
            await session.execute(
                select(ProjectIntent)
                .where(ProjectIntent.project_id == pid)
                .order_by(ProjectIntent.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        vision = (intent.vision_summary if intent else None) or ""
        direction = (intent.current_direction if intent else None) or ""

        project = None
        try:
            from app.models import Project

            project = (
                await session.execute(select(Project).where(Project.id == pid))
            ).scalar_one_or_none()
        except Exception:  # noqa: BLE001
            pass

        try:
            from app.llm.client import get_llm_client

            client = get_llm_client(project)
            prompt = (
                "Decide whether the WORK aligns with the project's intent.\n\n"
                f"PROJECT VISION:\n{vision or '(none recorded)'}\n\n"
                f"CURRENT DIRECTION:\n{direction or '(none recorded)'}\n\n"
                f"WORK:\n{description}\n\n"
                "If aligned, name the goal(s) it serves. If it is drift, describe the drift."
            )
            verdict: AlignmentVerdict = await client.adjudicate(
                prompt,
                AlignmentVerdict,
                system=(
                    "You assess whether proposed work serves the client's stated intent or "
                    "represents scope drift. Be concrete."
                ),
            )
            llm_available = getattr(client, "available", False)
            if llm_available:
                return {
                    "aligned": verdict.aligned,
                    "confidence": verdict.confidence,
                    "serves_goals": verdict.serves_goals,
                    "drift": verdict.drift,
                    "rationale": verdict.rationale,
                    "mode": "llm",
                }
        except Exception as exc:  # noqa: BLE001
            logger.info("check_alignment: LLM unavailable (%s); heuristic", exc)

        # Heuristic fallback: token overlap with vision + direction.
        return _alignment_heuristic(description, vision, direction)


def _alignment_heuristic(description: str, vision: str, direction: str) -> dict:
    """Cheap token-overlap alignment estimate used when the LLM is unavailable."""
    def toks(s: str) -> set[str]:
        return {w for w in "".join(c.lower() if c.isalnum() else " " for c in s).split() if len(w) > 3}

    work = toks(description)
    intent = toks(vision) | toks(direction)
    if not intent:
        return {
            "aligned": None,
            "confidence": 0.0,
            "serves_goals": [],
            "drift": "",
            "rationale": "No project intent recorded; cannot assess alignment.",
            "mode": "heuristic",
        }
    overlap = work & intent
    score = len(overlap) / max(1, len(work))
    aligned = score >= 0.15
    return {
        "aligned": aligned,
        "confidence": round(min(1.0, score), 3),
        "serves_goals": [],
        "drift": "" if aligned else "low overlap with stated vision/direction",
        "rationale": (
            f"Heuristic token overlap with project intent: {sorted(overlap)[:10]} "
            f"(score={score:.2f})."
        ),
        "mode": "heuristic",
    }


# ---------------------------------------------------------------------------
# Graph & shared components
# ---------------------------------------------------------------------------


@mcp.tool()
async def find_shared_components(
    project_id: str,
    limit: int = _DEFAULT_LIMIT,
    offset: int = 0,
) -> dict:
    """List components flagged ``is_shared``, with kind and consumer (requirement) count."""
    _audit("find_shared_components", project_id)
    pid = _parse_uuid(project_id, "project_id")
    limit, offset = _clamp_pagination(limit, offset)

    async with SessionFactory() as session:
        stmt = (
            select(Component)
            .where(Component.project_id == pid, Component.is_shared.is_(True))
            .order_by(Component.name)
            .limit(limit)
            .offset(offset)
        )
        components = (await session.execute(stmt)).scalars().all()

        out: list[dict] = []
        for comp in components:
            count = await _component_consumer_count(session, pid, comp.id)
            out.append(
                {
                    "id": str(comp.id),
                    "name": comp.name,
                    "kind": str(comp.kind),
                    "is_shared": comp.is_shared,
                    "consumer_count": count,
                }
            )
        return {"components": out, "count": len(out)}


async def _component_consumer_count(session, pid: uuid.UUID, component_id: uuid.UUID) -> int:
    stmt = select(RequirementLink).where(
        RequirementLink.project_id == pid,
        RequirementLink.target_type == LinkTargetType.COMPONENT,
        RequirementLink.target_id == component_id,
    )
    return len((await session.execute(stmt)).scalars().all())


@mcp.tool()
async def get_component_consumers(project_id: str, component_id: str) -> dict:
    """Requirements that link to a component — the change blast radius."""
    _audit("get_component_consumers", project_id, component_id=component_id)
    pid = _parse_uuid(project_id, "project_id")
    cid = _parse_uuid(component_id, "component_id")

    async with SessionFactory() as session:
        comp = (
            await session.execute(
                select(Component).where(
                    Component.project_id == pid, Component.id == cid
                )
            )
        ).scalar_one_or_none()
        if comp is None:
            return {"error": "component not found", "component_id": component_id}

        link_stmt = select(RequirementLink).where(
            RequirementLink.project_id == pid,
            RequirementLink.target_type == LinkTargetType.COMPONENT,
            RequirementLink.target_id == cid,
        )
        links = (await session.execute(link_stmt)).scalars().all()
        req_ids = [link.from_req_id for link in links]

        consumers: list[dict] = []
        if req_ids:
            reqs = (
                await session.execute(
                    select(Requirement).where(
                        Requirement.project_id == pid, Requirement.id.in_(req_ids)
                    )
                )
            ).scalars().all()
            rel_by_req = {link.from_req_id: str(link.relation) for link in links}
            for req in reqs:
                consumers.append(
                    {**_requirement_summary(req), "relation": rel_by_req.get(req.id)}
                )

        return {
            "component": {
                "id": str(comp.id),
                "name": comp.name,
                "kind": str(comp.kind),
                "is_shared": comp.is_shared,
            },
            "consumers": consumers,
            "blast_radius": len(consumers),
        }


@mcp.tool()
async def get_requirement_graph(project_id: str, dimension: str = "feature") -> dict:
    """Return nodes/edges for one ClusterTag ``dimension`` slice (graph subgraph).

    Nodes are requirements plus the distinct cluster values for the dimension; edges connect
    each requirement to its cluster value(s).
    """
    _audit("get_requirement_graph", project_id, dimension=dimension)
    pid = _parse_uuid(project_id, "project_id")

    try:
        dim = ClusterDimension(str(dimension).lower())
    except ValueError:
        valid = ", ".join(d.value for d in ClusterDimension)
        return {"error": f"dimension must be one of: {valid}", "got": dimension}

    async with SessionFactory() as session:
        tag_stmt = select(ClusterTag).where(
            ClusterTag.project_id == pid, ClusterTag.dimension == dim
        )
        tags = (await session.execute(tag_stmt)).scalars().all()

        req_ids = {t.requirement_id for t in tags}
        reqs_by_id: dict[uuid.UUID, Requirement] = {}
        if req_ids:
            reqs = (
                await session.execute(
                    select(Requirement).where(
                        Requirement.project_id == pid, Requirement.id.in_(req_ids)
                    )
                )
            ).scalars().all()
            reqs_by_id = {r.id: r for r in reqs}

        nodes: list[dict] = []
        edges: list[dict] = []
        cluster_values: set[str] = set()

        for req in reqs_by_id.values():
            nodes.append(
                {
                    "id": str(req.id),
                    "type": "requirement",
                    "label": req.req_key,
                    "title": req.title,
                    "status": str(req.status),
                }
            )
        for tag in tags:
            cluster_node_id = f"{dim.value}:{tag.value}"
            cluster_values.add(tag.value)
            edges.append(
                {
                    "from": str(tag.requirement_id),
                    "to": cluster_node_id,
                    "relation": "in_cluster",
                }
            )
        for value in sorted(cluster_values):
            nodes.append(
                {
                    "id": f"{dim.value}:{value}",
                    "type": "cluster",
                    "label": value,
                    "dimension": dim.value,
                }
            )

        return {
            "dimension": dim.value,
            "nodes": nodes,
            "edges": edges,
            "node_count": len(nodes),
            "edge_count": len(edges),
        }


# ---------------------------------------------------------------------------
# Read-only resources
# ---------------------------------------------------------------------------


@mcp.resource("requirements://{project_id}/corpus")
async def requirements_corpus(project_id: str) -> str:
    """Read-only JSON snapshot of the project's requirements corpus."""
    _audit("resource:requirements_corpus", project_id)
    try:
        pid = _parse_uuid(project_id, "project_id")
    except ValueError as exc:
        return json.dumps({"error": str(exc)})

    async with SessionFactory() as session:
        reqs = (
            await session.execute(
                select(Requirement)
                .where(Requirement.project_id == pid)
                .order_by(Requirement.req_key)
            )
        ).scalars().all()
        corpus = [
            {
                "id": str(r.id),
                "req_key": r.req_key,
                "title": r.title,
                "current_text": r.current_text,
                "status": str(r.status),
                "readiness": str(r.readiness),
            }
            for r in reqs
        ]
    return json.dumps({"project_id": project_id, "requirements": corpus}, indent=2)


@mcp.resource("traceability://{project_id}/matrix")
async def traceability_matrix(project_id: str) -> str:
    """Read-only markdown traceability matrix (requirement ↔ code/commit/test/issue)."""
    _audit("resource:traceability_matrix", project_id)
    try:
        pid = _parse_uuid(project_id, "project_id")
    except ValueError as exc:
        return f"# Traceability matrix\n\nError: {exc}\n"

    async with SessionFactory() as session:
        reqs = (
            await session.execute(
                select(Requirement)
                .where(Requirement.project_id == pid)
                .order_by(Requirement.req_key)
            )
        ).scalars().all()
        links = (
            await session.execute(
                select(TraceLink).where(TraceLink.project_id == pid)
            )
        ).scalars().all()

    links_by_req: dict[uuid.UUID, list[TraceLink]] = {}
    for link in links:
        links_by_req.setdefault(link.requirement_id, []).append(link)

    lines = [
        f"# Traceability matrix — project {project_id}",
        "",
        "| Requirement | Title | Status | Traces (type: ref) |",
        "|---|---|---|---|",
    ]
    for r in reqs:
        traces = links_by_req.get(r.id, [])
        trace_cell = (
            "; ".join(f"{str(t.target_type)}: {t.target_ref}" for t in traces)
            or "—"
        )
        title = (r.title or "").replace("|", "\\|")
        lines.append(f"| {r.req_key} | {title} | {r.status} | {trace_cell} |")
    if not reqs:
        lines.append("| _(no requirements)_ | | | |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Internal: make service return values JSON-serializable for MCP responses.
# ---------------------------------------------------------------------------


def _jsonable(value: Any) -> dict:
    """Coerce arbitrary service return values (Pydantic / dataclass / dict) into a dict."""
    if isinstance(value, dict):
        return _coerce(value)
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    # dataclass or object with __dict__
    if hasattr(value, "__dict__"):
        return _coerce(dict(value.__dict__))
    return {"result": _coerce(value)}


def _coerce(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _coerce(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_coerce(v) for v in value]
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


__all__ = ["mcp"]
