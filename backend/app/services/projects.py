"""Project service: create/list/get tenant roots."""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project
from app.schemas.projects import ProjectCreate
from app.services.common import NotFoundError, record_event


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "project"


async def create_project(session: AsyncSession, data: ProjectCreate) -> Project:
    slug = data.slug or _slugify(data.name)
    # Ensure slug uniqueness by suffixing if needed.
    base = slug
    n = 1
    while (
        await session.execute(select(Project.id).where(Project.slug == slug))
    ).first() is not None:
        n += 1
        slug = f"{base}-{n}"

    project = Project(
        name=data.name,
        slug=slug,
        llm_provider=data.llm_provider,
        llm_model=data.llm_model,
        canonical_lang=data.canonical_lang,
        default_output_lang=data.default_output_lang,
    )
    session.add(project)
    await session.flush()
    record_event(
        session,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="created",
        payload={"name": project.name, "slug": project.slug},
        actor="api",
    )
    # Durable before the response: callers immediately create sources against this project,
    # and get_session's teardown commit lands after the response is dispatched.
    await session.commit()
    return project


async def list_projects(session: AsyncSession) -> list[Project]:
    stmt = select(Project).order_by(Project.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"project {project_id} not found")
    return project
