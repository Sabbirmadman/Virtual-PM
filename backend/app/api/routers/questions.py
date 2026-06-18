"""Clarification questions router (nested under a project)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import http_404
from app.db.session import get_session
from app.models.enums import QuestionStatus
from app.schemas.questions import (
    ClarificationQuestionRead,
    QuestionAnswer,
    QuestionSend,
)
from app.services import questions as questions_service
from app.services.common import NotFoundError

router = APIRouter(prefix="/projects/{project_id}/questions", tags=["questions"])


@router.get("", response_model=list[ClarificationQuestionRead])
async def list_questions(
    project_id: uuid.UUID,
    status: QuestionStatus | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[ClarificationQuestionRead]:
    questions = await questions_service.list_questions(session, project_id, status=status)
    return [ClarificationQuestionRead.model_validate(q) for q in questions]


@router.get("/{question_id}", response_model=ClarificationQuestionRead)
async def get_question(
    project_id: uuid.UUID,
    question_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> ClarificationQuestionRead:
    try:
        question = await questions_service.get_question(session, project_id, question_id)
    except NotFoundError as exc:
        raise http_404(exc)
    return ClarificationQuestionRead.model_validate(question)


@router.post("/{question_id}/send", response_model=ClarificationQuestionRead)
async def send_question(
    project_id: uuid.UUID,
    question_id: uuid.UUID,
    data: QuestionSend,
    session: AsyncSession = Depends(get_session),
) -> ClarificationQuestionRead:
    try:
        question = await questions_service.send_question(
            session, project_id, question_id, actor=data.actor
        )
    except NotFoundError as exc:
        raise http_404(exc)
    return ClarificationQuestionRead.model_validate(question)


@router.post("/{question_id}/answer", response_model=ClarificationQuestionRead)
async def answer_question(
    project_id: uuid.UUID,
    question_id: uuid.UUID,
    data: QuestionAnswer,
    session: AsyncSession = Depends(get_session),
) -> ClarificationQuestionRead:
    try:
        question = await questions_service.answer_question(
            session,
            project_id,
            question_id,
            answer_source_id=data.answer_source_id,
            actor=data.actor,
        )
    except NotFoundError as exc:
        raise http_404(exc)
    return ClarificationQuestionRead.model_validate(question)
