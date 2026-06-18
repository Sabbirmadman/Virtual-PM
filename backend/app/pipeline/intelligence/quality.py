"""D2 — Quality / readiness lint.

A rules-based linter (requirements smells) runs first, always available offline.
An LLM ``QualityReport`` augments it when the LLM layer is up. Findings are written
as ``QualityFinding`` rows and, when the target is an existing Requirement, the
requirement's ``readiness`` verdict is set. PROPOSE-only: it never changes a
requirement's *status* (that goes through the state machine on approval).
"""
from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy import select

from app.models import (
    ChangeProposal,
    Extraction,
    Project,
    QualityFinding,
    Requirement,
)
from app.models.enums import ProposalStatus, Readiness, RequirementStatus, Severity
from app.pipeline import _llm

logger = logging.getLogger(__name__)

# Requirements-smell rules: (rule_name, regex, severity, suggestion).
_SMELL_RULES: list[tuple[str, re.Pattern[str], Severity, str]] = [
    (
        "subjective",
        re.compile(
            r"\b(user[- ]friendly|easy|intuitive|simple|fast|slow|good|bad|nice|"
            r"flexible|robust|seamless|efficient|modern|state[- ]of[- ]the[- ]art)\b",
            re.I,
        ),
        Severity.MEDIUM,
        "Replace the subjective term with a measurable, testable criterion.",
    ),
    (
        "ambiguous",
        re.compile(r"\b(etc\.?|and/or|as appropriate|if necessary|where possible|some|various)\b", re.I),
        Severity.MEDIUM,
        "Remove the ambiguous phrase and enumerate the exact cases.",
    ),
    (
        "vague_quantifier",
        re.compile(r"\b(several|many|few|most|minimal|maximal|sufficient|adequate|approximately|about)\b", re.I),
        Severity.MEDIUM,
        "Specify an exact quantity, threshold, or range.",
    ),
    (
        "non_verifiable",
        re.compile(r"\b(support|handle|process|manage|deal with)\b", re.I),
        Severity.LOW,
        "State the observable behavior so the requirement is testable.",
    ),
    (
        "optionality",
        re.compile(r"\b(may|might|could|should|optionally|if possible|can)\b", re.I),
        Severity.LOW,
        "Use 'shall' (mandatory) or split optional behavior into its own requirement.",
    ),
    (
        "negative",
        re.compile(r"\b(not|no|never|without|exclude|prevent)\b", re.I),
        Severity.INFO,
        "Prefer stating the desired (positive) behavior where feasible.",
    ),
]

_QUALITY_SYSTEM = (
    "You are a requirements quality reviewer applying INVEST and EARS standards. "
    "Score readiness (ready/needs_detail/vague) and list specific findings with a "
    "rule name, severity, the offending span, and a rewrite suggestion."
)


def lint_text(text: str) -> list[dict]:
    """Run the regex smell rules over a requirement's text. Returns finding dicts."""
    findings: list[dict] = []
    if not text:
        return findings
    for rule, pattern, severity, suggestion in _SMELL_RULES:
        for m in pattern.finditer(text):
            findings.append(
                {
                    "rule": rule,
                    "severity": severity,
                    "span": {"start": m.start(), "end": m.end(), "text": m.group(0)},
                    "suggestion": suggestion,
                }
            )
    return findings


def _readiness_from_findings(findings: list[dict]) -> Readiness:
    sev_rank = {Severity.HIGH: 3, Severity.MEDIUM: 2, Severity.LOW: 1, Severity.INFO: 0}
    worst = max((sev_rank.get(f["severity"], 0) for f in findings), default=0)
    if worst >= 2:
        return Readiness.VAGUE
    if worst == 1:
        return Readiness.NEEDS_DETAIL
    return Readiness.READY


def _serialize_finding(f: dict) -> dict:
    """Turn an internal finding dict into a JSON-safe summary (for proposal.diff)."""
    sev = f.get("severity")
    span = f.get("span") or {}
    return {
        "rule": f.get("rule"),
        "severity": str(sev) if sev is not None else None,
        "span": span.get("text") if isinstance(span, dict) else None,
        "suggestion": f.get("suggestion"),
    }


async def lint_extraction(
    client, QualityReport, text: str
) -> tuple[Readiness, list[dict]]:
    """Lint a single extraction's text (rules + optional LLM). Returns (readiness, findings).

    Findings are JSON-safe summary dicts (rule/severity/span/suggestion) suitable for
    stashing on a ChangeProposal's ``diff`` column — this is the reviewer's readiness hint
    before any Requirement exists. Resilient: the LLM augmentation is best-effort.
    """
    rule_findings = lint_text(text)
    readiness = _readiness_from_findings(rule_findings)

    if client is not None and QualityReport is not None:
        report = await _llm.call(
            client, "classify", text, QualityReport, system=_QUALITY_SYSTEM
        )
        if report is not None:
            readiness = _map_readiness(report.readiness)
            for item in report.findings:
                rule_findings.append(
                    {
                        "rule": item.rule or "llm",
                        "severity": _map_severity(item.severity),
                        "span": {"text": item.span} if item.span else None,
                        "suggestion": item.suggestion,
                    }
                )

    return readiness, [_serialize_finding(f) for f in rule_findings]


async def lint_proposals(session, project_id: uuid.UUID | str) -> int:
    """Pre-approval lint: stash a readiness hint on each PENDING ChangeProposal.

    Since ``QualityFinding`` requires a ``requirement_id`` (which doesn't exist before
    approval), the per-extraction readiness verdict + smell summary is stored under the
    proposal's existing ``diff`` JSON column at ``diff["quality"]`` so the reviewer sees a
    readiness hint. Idempotent: only proposals lacking a quality hint are re-linted. Returns
    the number of proposals enriched.
    """
    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import QualityReport
    except Exception:
        QualityReport = None  # type: ignore

    proposals = (
        await session.execute(
            select(ChangeProposal).where(
                ChangeProposal.project_id == project_id,
                ChangeProposal.status == ProposalStatus.PENDING,
            )
        )
    ).scalars().all()

    enriched = 0
    for proposal in proposals:
        diff = proposal.diff or {}
        if isinstance(diff, dict) and "quality" in diff:
            continue  # already hinted — idempotent
        text = proposal.after or proposal.before or ""
        if not text:
            continue
        readiness, findings = await lint_extraction(client, QualityReport, text)
        new_diff = dict(diff) if isinstance(diff, dict) else {}
        new_diff["quality"] = {"readiness": str(readiness), "findings": findings}
        proposal.diff = new_diff
        enriched += 1

    await session.flush()
    return enriched


async def lint_quality(session, project_id: uuid.UUID | str) -> list[QualityFinding]:
    """Post-approval lint: set ``readiness`` + write QualityFinding rows on requirements.

    Targets draft/needs-detail/vague requirements (those still being shaped). Idempotent:
    clears each requirement's prior QualityFinding rows before re-linting so re-running the
    baseline pass doesn't accumulate duplicates. Sets ``requirement.readiness`` (a propose,
    not a status change — the gate reads readiness on transition).
    """
    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import QualityReport
    except Exception:
        QualityReport = None  # type: ignore

    created: list[QualityFinding] = []

    # Target draft/needs-detail/vague requirements (those still being shaped).
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status.in_(
                    [
                        RequirementStatus.DRAFT,
                        RequirementStatus.NEEDS_DETAIL,
                        RequirementStatus.VAGUE,
                    ]
                ),
            )
        )
    ).scalars().all()

    for req in reqs:
        # Idempotent: drop prior findings for this requirement before re-linting.
        prior = (
            await session.execute(
                select(QualityFinding).where(
                    QualityFinding.project_id == project_id,
                    QualityFinding.requirement_id == req.id,
                )
            )
        ).scalars().all()
        for old in prior:
            await session.delete(old)

        text = req.current_text or req.title or ""
        rule_findings = lint_text(text)
        readiness = _readiness_from_findings(rule_findings)

        if client is not None and QualityReport is not None:
            report = await _llm.call(
                client, "classify", text, QualityReport, system=_QUALITY_SYSTEM
            )
            if report is not None:
                readiness = _map_readiness(report.readiness)
                for item in report.findings:
                    rule_findings.append(
                        {
                            "rule": item.rule or "llm",
                            "severity": _map_severity(item.severity),
                            "span": {"text": item.span} if item.span else None,
                            "suggestion": item.suggestion,
                        }
                    )

        for f in rule_findings:
            finding = QualityFinding(
                project_id=project_id,
                requirement_id=req.id,
                rule=f["rule"],
                severity=f["severity"],
                span=f.get("span"),
                suggestion=f.get("suggestion"),
            )
            session.add(finding)
            created.append(finding)

        # Set the readiness verdict on the requirement (propose; not a status change).
        req.readiness = readiness

    await session.flush()
    return created


def _map_readiness(value: str) -> Readiness:
    try:
        return Readiness(value)
    except ValueError:
        return Readiness.NEEDS_DETAIL


def _map_severity(value: str) -> Severity:
    try:
        return Severity(value)
    except ValueError:
        return Severity.INFO
