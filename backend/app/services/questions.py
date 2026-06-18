"""ClarificationQuestion service: list/get + send/answer transitions."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ClarificationQuestion
from app.models.enums import QuestionStatus
from app.services.common import fetch_scoped, record_event


async def list_questions(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    status: QuestionStatus | None = None,
) -> list[ClarificationQuestion]:
    stmt = select(ClarificationQuestion).where(
        ClarificationQuestion.project_id == project_id
    )
    if status is not None:
        stmt = stmt.where(ClarificationQuestion.status == status)
    stmt = stmt.order_by(ClarificationQuestion.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


async def get_question(
    session: AsyncSession, project_id: uuid.UUID, question_id: uuid.UUID
) -> ClarificationQuestion:
    return await fetch_scoped(session, ClarificationQuestion, project_id, question_id)


async def send_question(
    session: AsyncSession,
    project_id: uuid.UUID,
    question_id: uuid.UUID,
    *,
    actor: str | None = None,
) -> ClarificationQuestion:
    q = await fetch_scoped(session, ClarificationQuestion, project_id, question_id)
    q.status = QuestionStatus.SENT
    record_event(
        session,
        project_id=project_id,
        entity_type="clarification_question",
        entity_id=q.id,
        action="sent",
        payload={},
        actor=actor or "api",
    )
    await session.flush()
    return q


async def answer_question(
    session: AsyncSession,
    project_id: uuid.UUID,
    question_id: uuid.UUID,
    *,
    answer_source_id: uuid.UUID | None = None,
    actor: str | None = None,
) -> ClarificationQuestion:
    q = await fetch_scoped(session, ClarificationQuestion, project_id, question_id)
    q.status = QuestionStatus.ANSWERED
    if answer_source_id is not None:
        q.answer_source_id = answer_source_id
    record_event(
        session,
        project_id=project_id,
        entity_type="clarification_question",
        entity_id=q.id,
        action="answered",
        payload={"answer_source_id": str(answer_source_id) if answer_source_id else None},
        actor=actor or "api",
    )
    await session.flush()
    return q
