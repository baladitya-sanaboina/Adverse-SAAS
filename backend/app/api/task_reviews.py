"""Approve or ask for changes on submitted work (owner decisions 2026-12-08).

- Admin:   POST /company/tasks/{id}/changes
- Manager: POST /workspace/tasks/{id}/changes (the task's manager, or write access to its client)
- Client:  GET /client-portal/reviews, POST .../{id}/approve, POST .../{id}/changes
- Reviews page for the team (2026-12-11): GET /company/reviews (Admin: every review) and
  GET /workspace/reviews (a manager or employee: the tasks they are assigned to or monitor).
Each note: text, where in the video, a voice note and a screenshot (multipart form). The voice
note and screenshot are downloaded from .../changes/{change id}/voice|image.
"""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, File, Form, UploadFile
from fastapi.responses import FileResponse

from app.middleware.authentication import AuthenticatedContext
from app.schemas.authentication import AuthContext
from app.schemas.production import (
    AdminTaskDetailResponse,
    ClientReviewApproval,
    ClientReviewListResponse,
    ClientWeeklyDelivery,
    TeamReviewListResponse,
    WorkerTaskDetailResponse,
)
from app.schemas.registration import ErrorResponse
from app.services.task_review_service import ChangeInput, task_review_service
from app.services.task_service import task_service

admin_router = APIRouter(prefix="/company/tasks", tags=["task-reviews"])
staff_router = APIRouter(prefix="/workspace/tasks", tags=["task-reviews"])
client_router = APIRouter(prefix="/client-portal/reviews", tags=["task-reviews"])
admin_reviews_router = APIRouter(prefix="/company/reviews", tags=["task-reviews"])
staff_reviews_router = APIRouter(prefix="/workspace/reviews", tags=["task-reviews"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "You cannot do this on this task."},
    404: {"model": ErrorResponse, "description": "The task or file was not found."},
    409: {"model": ErrorResponse, "description": "The work is not waiting for review."},
    410: {"model": ErrorResponse, "description": "The voice note has expired."},
    413: {"model": ErrorResponse, "description": "The file is too large."},
    422: {"model": ErrorResponse, "description": "Nothing was written or attached."},
}
FileKind = Literal["voice", "image"]


def _change(
    body: str,
    video_timestamp: str,
    voice: UploadFile | None,
    seconds: int | None,
    image: UploadFile | None,
    submission_version: int | None,
) -> ChangeInput:
    # Browsers send an empty file part when nothing was chosen.
    voice = voice if voice is not None and voice.filename else None
    image = image if image is not None and image.filename else None
    return ChangeInput(body, video_timestamp or None, voice, seconds, image, submission_version)


def _file(context: AuthContext, task_id: UUID, change_id: UUID, kind: str) -> FileResponse:
    found = task_review_service.change_file(context, task_id, change_id, kind)
    return FileResponse(
        found.path,
        media_type=found.mime,
        filename=found.name,
        headers={"Cache-Control": "private, no-store"},
    )


@admin_router.post(
    "/{task_id}/changes",
    response_model=AdminTaskDetailResponse,
    summary="Ask for changes on submitted work (moves it to Review)",
    responses=ERRORS,
)
def admin_request_changes(
    task_id: UUID,
    context: AuthenticatedContext,
    body: str = Form(""),
    video_timestamp: str = Form(""),
    voice_seconds: int | None = Form(None),
    voice: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    submission_version: Annotated[int | None, Form(ge=0)] = None,
) -> AdminTaskDetailResponse:
    change = _change(body, video_timestamp, voice, voice_seconds, image, submission_version)
    task_review_service.request_changes_admin(context, task_id, change)
    return task_service.get_task(context, task_id)


@admin_router.get(
    "/{task_id}/changes/{change_id}/{kind}", summary="A voice note or screenshot", responses=ERRORS
)
def admin_change_file(
    task_id: UUID, change_id: UUID, kind: FileKind, context: AuthenticatedContext
) -> FileResponse:
    return _file(context, task_id, change_id, kind)


@staff_router.post(
    "/{task_id}/changes",
    response_model=WorkerTaskDetailResponse,
    summary="The task's manager asks for changes on submitted work",
    responses=ERRORS,
)
def staff_request_changes(
    task_id: UUID,
    context: AuthenticatedContext,
    body: str = Form(""),
    video_timestamp: str = Form(""),
    voice_seconds: int | None = Form(None),
    voice: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    submission_version: Annotated[int | None, Form(ge=0)] = None,
) -> WorkerTaskDetailResponse:
    change = _change(body, video_timestamp, voice, voice_seconds, image, submission_version)
    task_review_service.request_changes_worker(context, task_id, change)
    return task_service.get_worker_task(context, task_id)


@staff_router.get(
    "/{task_id}/changes/{change_id}/{kind}", summary="A voice note or screenshot", responses=ERRORS
)
def staff_change_file(
    task_id: UUID, change_id: UUID, kind: FileKind, context: AuthenticatedContext
) -> FileResponse:
    return _file(context, task_id, change_id, kind)


@admin_reviews_router.get(
    "",
    response_model=TeamReviewListResponse,
    summary="Every video in review, plus the latest approved ones (Admin)",
    responses=ERRORS,
)
def admin_reviews(context: AuthenticatedContext) -> TeamReviewListResponse:
    return task_review_service.team_reviews(context, admin=True)


@staff_reviews_router.get(
    "",
    response_model=TeamReviewListResponse,
    summary="Videos in review on the tasks I am assigned to or monitor (no prices)",
    responses=ERRORS,
)
def staff_reviews(context: AuthenticatedContext) -> TeamReviewListResponse:
    return task_review_service.team_reviews(context, admin=False)


@staff_reviews_router.get(
    "/{task_id}",
    response_model=WorkerTaskDetailResponse,
    summary="One review: the task with its videos and changes (no prices)",
    responses=ERRORS,
)
def staff_review(task_id: UUID, context: AuthenticatedContext) -> WorkerTaskDetailResponse:
    return task_service.get_worker_task(context, task_id)


@client_router.get(
    "",
    response_model=ClientReviewListResponse,
    summary="My videos waiting for my review or being changed (no prices, no editor names)",
    responses=ERRORS,
)
def client_reviews(context: AuthenticatedContext) -> ClientReviewListResponse:
    return task_review_service.client_reviews(context)


@client_router.get(
    "/weekly",
    response_model=ClientWeeklyDelivery,
    summary="My weekly delivery and publication summary",
    responses=ERRORS,
)
def client_weekly_delivery(
    context: AuthenticatedContext, previous: bool = False
) -> ClientWeeklyDelivery:
    return task_review_service.weekly_delivery(context, previous)


@client_router.post(
    "/{task_id}/approve",
    response_model=ClientReviewListResponse,
    summary="Approve my video",
    responses=ERRORS,
)
def client_approve(
    task_id: UUID,
    context: AuthenticatedContext,
    approval: Annotated[ClientReviewApproval | None, Body()] = None,
) -> ClientReviewListResponse:
    task_review_service.approve_client(
        context, task_id, approval.expected_submission_version if approval else None
    )
    return task_review_service.client_reviews(context)


@client_router.post(
    "/{task_id}/changes",
    response_model=ClientReviewListResponse,
    summary="Ask for changes on my video",
    responses=ERRORS,
)
def client_request_changes(
    task_id: UUID,
    context: AuthenticatedContext,
    body: str = Form(""),
    video_timestamp: str = Form(""),
    voice_seconds: int | None = Form(None),
    voice: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    submission_version: Annotated[int | None, Form(ge=0)] = None,
) -> ClientReviewListResponse:
    change = _change(body, video_timestamp, voice, voice_seconds, image, submission_version)
    task_review_service.request_changes_client(context, task_id, change)
    return task_review_service.client_reviews(context)


@client_router.get(
    "/{task_id}/changes/{change_id}/{kind}", summary="My voice note or screenshot", responses=ERRORS
)
def client_change_file(
    task_id: UUID, change_id: UUID, kind: FileKind, context: AuthenticatedContext
) -> FileResponse:
    return _file(context, task_id, change_id, kind)
