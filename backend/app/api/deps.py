"""Shared router dependencies / exception mapping."""
from __future__ import annotations

from fastapi import HTTPException, status

from app.services.common import NotFoundError
from app.state.machine import TransitionError


def http_404(exc: NotFoundError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


def http_409(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


def http_422(exc: TransitionError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
