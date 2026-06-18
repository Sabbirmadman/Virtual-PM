"""Seed a demo project with a tiny text Source, then kick off processing.

Run against a real (Postgres) database after migrations:

    cd backend
    alembic upgrade head
    python -m scripts.seed

The script:
  1. creates (or reuses) a demo Project,
  2. attaches one small text Source containing a couple of requirements,
  3. enqueues/calls the pipeline's ``process_source`` if available (Agent D's worker layer);
     if that layer isn't ready it just leaves the Source in ``pending`` and says so.

It uses the app's own ``SessionFactory`` so it talks to whatever DATABASE_URL is configured.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.session import SessionFactory
from app.models import Project, Source
from app.models.enums import SourceType

DEMO_SLUG = "demo"

DEMO_TEXT = (
    "Acme Notes — client brief.\n\n"
    "The system shall allow a user to create a note with a title and body. "
    "When a user deletes a note, the system shall move it to a trash folder for 30 days "
    "before permanent deletion. "
    "The application should support searching notes by keyword. "
    "Users want to share a note with another user via a link."
)


async def seed() -> None:
    async with SessionFactory() as session:
        # 1. Project (idempotent on slug).
        existing = (
            await session.execute(select(Project).where(Project.slug == DEMO_SLUG))
        ).scalar_one_or_none()
        if existing is not None:
            project = existing
            print(f"[seed] reusing existing project {project.id} (slug={project.slug!r})")
        else:
            project = Project(
                name="Demo — Acme Notes",
                slug=DEMO_SLUG,
                llm_provider=None,  # falls back to settings
                llm_model=None,
                canonical_lang="en",
                default_output_lang="en",
            )
            session.add(project)
            await session.flush()
            print(f"[seed] created project {project.id} (slug={project.slug!r})")

        # 2. A tiny text Source carrying a couple of requirements.
        source = Source(
            project_id=project.id,
            type=SourceType.TXT,
            channel="seed",
            original_uri="seed://demo/brief.txt",
            parsed_text=DEMO_TEXT,
            lang="en",
            received_at=datetime.now(timezone.utc),
            status="pending",
        )
        session.add(source)
        await session.flush()
        print(f"[seed] created source {source.id} (type={source.type}, status={source.status})")

        await session.commit()
        source_id = source.id
        project_id = project.id

    # 3. Process the source through the pipeline if the worker layer is available.
    await _process_or_enqueue(project_id, source_id)

    print("[seed] done.")
    print(f"[seed]   project_id = {project_id}")
    print(f"[seed]   source_id  = {source_id}")


async def _process_or_enqueue(project_id, source_id) -> None:
    """Try to enqueue the SAQ task; fall back to a direct in-process call; else skip cleanly."""
    # Preferred: enqueue the registered SAQ task so the worker picks it up.
    try:
        from app.workers.queue import queue  # type: ignore

        await queue.enqueue("ingest_source", source_id=str(source_id))
        print(f"[seed] enqueued SAQ task ingest_source(source_id={source_id})")
        return
    except Exception as exc:  # noqa: BLE001 - any failure means fall through
        print(f"[seed] could not enqueue SAQ task ({exc!r}); trying a direct call ...")

    # Fallback: call the pipeline orchestrator directly in-process.
    try:
        from app.pipeline import process_source  # type: ignore

        async with SessionFactory() as session:
            await process_source(session, source_id)
            await session.commit()
        print(f"[seed] ran process_source(source_id={source_id}) in-process")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"[seed] pipeline not available ({exc!r}); leaving source in 'pending'.")
        print("[seed] start the worker (python -m scripts.run_worker) or wait for Agent D.")


if __name__ == "__main__":
    asyncio.run(seed())
