"""Task drafts (owner request 2026-12-03): unfinished task forms, kept until saved or deleted."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.middleware.authentication import AuthenticatedContext
from app.schemas.registration import ErrorResponse
from app.services.task_draft_service import DraftList, DraftOut, DraftSave, task_draft_service

router = APIRouter(prefix="/company/task-drafts", tags=["tasks"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "Only the Company Admin keeps task drafts."},
    404: {"model": ErrorResponse, "description": "The draft was not found."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}


@router.get("", response_model=DraftList, summary="Task drafts", responses=ERRORS)
def drafts(context: AuthenticatedContext) -> DraftList:
    return task_draft_service.drafts(context)


@router.put("", response_model=DraftOut, summary="Save a task draft", responses=ERRORS)
def save(request: DraftSave, context: AuthenticatedContext) -> DraftOut:
    return task_draft_service.save(context, request)


@router.delete(
    "/{draft_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a draft for good",
    responses=ERRORS,
)
def delete(
    draft_id: UUID,
    context: AuthenticatedContext,
    keep_entry: bool = Query(False, description="The draft became a task that uses its entry."),
) -> None:
    task_draft_service.delete(context, draft_id, keep_entry)
