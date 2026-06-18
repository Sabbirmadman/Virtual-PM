"""D4 — Shared-component detection & linking.

Per requirement, extract component mentions (LLM ``ComponentMentions``; offline we
fall back to a naive noun-phrase heuristic). Resolve co-references across
requirements by normalized-name + embedding similarity, promote each distinct
component to a ``Component`` (``is_shared=True`` when more than one requirement
consumes it), and create ``RequirementLink`` rows (relation ``uses`` for single
consumers, ``shares`` for shared ones). PROPOSE-only (no requirement mutation).
"""
from __future__ import annotations

import logging
import re
import uuid
from collections import defaultdict

from sqlalchemy import select

from app.models import Component, Project, Requirement, RequirementLink
from app.models.enums import (
    ComponentKind,
    LinkRelation,
    LinkTargetType,
    RequirementStatus,
)
from app.pipeline import _llm
from app.pipeline.intelligence._vectors import cosine

logger = logging.getLogger(__name__)

NAME_MATCH_THRESHOLD = 0.60  # embedding sim for co-reference of differently-named mentions

_COMPONENT_SYSTEM = (
    "You extract the concrete components a requirement references: data entities, UI "
    "elements, logic units, and APIs. Return each with a name, a kind "
    "(data/ui/logic/api), and a short description."
)

_NOUN_PHRASE = re.compile(r"\b([A-Z][a-z]+(?:[A-Z][a-z]+)+|[a-z]+(?:[ -][a-z]+){0,2} (?:list|page|screen|button|form|field|service|api|table|entity))\b")


def _normalize(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _naive_mentions(text: str) -> list[dict]:
    """Offline heuristic: pull a few candidate component names from the text."""
    seen: set[str] = set()
    out: list[dict] = []
    for m in _NOUN_PHRASE.finditer(text or ""):
        name = m.group(0).strip()
        norm = _normalize(name)
        if norm in seen or len(norm) < 3:
            continue
        seen.add(norm)
        kind = ComponentKind.UI if re.search(r"page|screen|button|form|field", norm) else ComponentKind.DATA
        out.append({"name": name, "kind": kind.value, "description": ""})
    return out[:5]


async def detect_shared_components(session, project_id: uuid.UUID | str) -> list[Component]:
    """Detect/promote shared components and link consumers. Returns Components created."""
    reqs = (
        await session.execute(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.REMOVED,
            )
        )
    ).scalars().all()
    if not reqs:
        return []

    project = await session.get(Project, project_id)
    client = _llm.get_client(project) if project is not None else None
    try:
        from app.llm.schemas import ComponentMentions
    except Exception:
        ComponentMentions = None  # type: ignore

    # name(normalized) -> {"name","kind","consumers": set(req_id), "desc"}
    groups: dict[str, dict] = {}

    for req in reqs:
        text = req.current_text or req.title or ""
        mentions: list[dict]
        if client is not None and ComponentMentions is not None:
            result = await _llm.call(
                client, "extract", text, ComponentMentions, system=_COMPONENT_SYSTEM
            )
            mentions = (
                [m.model_dump() for m in result.mentions]
                if result is not None
                else _naive_mentions(text)
            )
        else:
            mentions = _naive_mentions(text)

        for mention in mentions:
            norm = _normalize(mention.get("name", ""))
            if not norm:
                continue
            grp = groups.setdefault(
                norm,
                {
                    "name": mention.get("name"),
                    "kind": mention.get("kind") or "logic",
                    "desc": mention.get("description") or "",
                    "consumers": set(),
                },
            )
            grp["consumers"].add(req.id)

    # Existing components to avoid duplicates (match by normalized name).
    existing = (
        await session.execute(
            select(Component).where(Component.project_id == project_id)
        )
    ).scalars().all()
    existing_by_name = {_normalize(c.name): c for c in existing}

    # Embed component group names so we can co-reference near-duplicate names.
    group_keys = list(groups.keys())
    name_vectors = await _llm.embed_texts([groups[k]["name"] or k for k in group_keys])
    vec_by_key = {}
    if name_vectors and len(name_vectors) == len(group_keys):
        vec_by_key = dict(zip(group_keys, name_vectors))

    # Merge groups whose names embed close together.
    merged: dict[str, dict] = {}
    for key in group_keys:
        target = key
        if vec_by_key:
            for existing_key in merged:
                if existing_key in vec_by_key and cosine(
                    vec_by_key[key], vec_by_key[existing_key]
                ) >= NAME_MATCH_THRESHOLD:
                    target = existing_key
                    break
        if target in merged:
            merged[target]["consumers"] |= groups[key]["consumers"]
        else:
            merged[target] = dict(groups[key])

    created: list[Component] = []
    for key, grp in merged.items():
        consumers = grp["consumers"]
        if not consumers:
            continue
        is_shared = len(consumers) > 1
        component = existing_by_name.get(key)
        if component is None:
            component = Component(
                project_id=project_id,
                kind=_map_kind(grp["kind"]),
                name=grp["name"] or key,
                canonical_description=grp["desc"] or None,
                is_shared=is_shared,
            )
            session.add(component)
            await session.flush()  # assign id for links
            created.append(component)
            existing_by_name[key] = component
        else:
            component.is_shared = component.is_shared or is_shared

        relation = LinkRelation.SHARES if is_shared else LinkRelation.USES
        await _ensure_links(session, project_id, consumers, component.id, relation)

    await session.flush()
    return created


async def _ensure_links(session, project_id, consumer_ids, component_id, relation) -> None:
    existing = (
        await session.execute(
            select(RequirementLink.from_req_id).where(
                RequirementLink.project_id == project_id,
                RequirementLink.target_type == LinkTargetType.COMPONENT,
                RequirementLink.target_id == component_id,
            )
        )
    ).scalars().all()
    have = set(existing)
    for req_id in consumer_ids:
        if req_id in have:
            continue
        session.add(
            RequirementLink(
                project_id=project_id,
                from_req_id=req_id,
                target_type=LinkTargetType.COMPONENT,
                target_id=component_id,
                relation=relation,
            )
        )


def _map_kind(value: str) -> ComponentKind:
    try:
        return ComponentKind(value)
    except (ValueError, TypeError):
        return ComponentKind.LOGIC
