"""Content calendar (Phase 13): Admin routes under /company/calendar, client routes under
/client-portal/calendar. Access rules live in calendar_service."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.middleware.authentication import AuthenticatedContext
from app.schemas.calendar import (
    CalendarEntryCreate,
    CalendarEntryResponse,
    CalendarEntryUpdate,
    CalendarListResponse,
    CalendarPlanCreate,
    CalendarPlanResponse,
    CalendarRecordingUpdate,
    CalendarServiceOption,
    CalendarTaskLink,
    StaffCalendarResponse,
)
from app.schemas.registration import ErrorResponse
from app.services.calendar_service import calendar_service

router = APIRouter(prefix="/company/calendar", tags=["content-calendar"])
client_router = APIRouter(prefix="/client-portal/calendar", tags=["client-portal"])
staff_router = APIRouter(prefix="/workspace/calendar", tags=["workspace"])
# Content calendars of the clients a manager or employee has access to (owner request 2026-11-26).
team_router = APIRouter(prefix="/workspace/content-calendar", tags=["workspace"])

ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not signed in."},
    403: {"model": ErrorResponse, "description": "Not allowed for this role."},
    404: {"model": ErrorResponse, "description": "Entry, client or task not found."},
    409: {"model": ErrorResponse, "description": "The entry is already in production."},
    413: {"model": ErrorResponse, "description": "File too large."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}


@router.post("/plan", response_model=CalendarPlanResponse, status_code=201, responses=ERRORS)
def admin_plan(request: CalendarPlanCreate, context: AuthenticatedContext) -> CalendarPlanResponse:
    return calendar_service.create_plan(context, request, "ADMIN")


@client_router.post("/plan", response_model=CalendarPlanResponse, status_code=201, responses=ERRORS)
def client_plan(request: CalendarPlanCreate, context: AuthenticatedContext) -> CalendarPlanResponse:
    return calendar_service.create_plan(context, request, "CLIENT")


@team_router.post("/plan", response_model=CalendarPlanResponse, status_code=201, responses=ERRORS)
def staff_plan(request: CalendarPlanCreate, context: AuthenticatedContext) -> CalendarPlanResponse:
    return calendar_service.create_plan(context, request, "STAFF")


# -- admin -----------------------------------------------------------------------------------


@router.get(
    "", response_model=CalendarListResponse, summary="All clients' entries", responses=ERRORS
)
def admin_list(
    context: AuthenticatedContext,
    client_id: UUID | None = Query(None),
    start: date | None = Query(None),
    end: date | None = Query(None),
) -> CalendarListResponse:
    return calendar_service.admin_list(context, client_id, start, end)


@router.get(
    "/services",
    response_model=list[CalendarServiceOption],
    summary="Services to pick for a video (the client's most used first)",
    responses=ERRORS,
)
def admin_services(
    context: AuthenticatedContext, client_id: UUID | None = Query(None)
) -> list[CalendarServiceOption]:
    return calendar_service.admin_services(context, client_id)


@router.post(
    "",
    response_model=CalendarEntryResponse,
    status_code=201,
    summary="Add an entry for a client",
    responses=ERRORS,
)
def admin_create(
    request: CalendarEntryCreate, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.admin_create(context, request)


@router.patch(
    "/recording", status_code=204, summary="Set recording status for videos", responses=ERRORS
)
def admin_recording(request: CalendarRecordingUpdate, context: AuthenticatedContext) -> Response:
    calendar_service.update_recording(context, request)
    return Response(status_code=204)


@router.patch(
    "/{entry_id}", response_model=CalendarEntryResponse, summary="Change an entry", responses=ERRORS
)
def admin_update(
    entry_id: UUID, request: CalendarEntryUpdate, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.admin_update(context, entry_id, request)


@router.delete("/{entry_id}", status_code=204, summary="Delete an entry", responses=ERRORS)
def admin_delete(entry_id: UUID, context: AuthenticatedContext) -> Response:
    calendar_service.admin_delete(context, entry_id)
    return Response(status_code=204)


@router.put(
    "/{entry_id}/task",
    response_model=CalendarEntryResponse,
    summary="Link a task to the entry (or unlink with null)",
    responses=ERRORS,
)
def admin_link_task(
    entry_id: UUID, request: CalendarTaskLink, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.link_task(context, entry_id, request.task_id)


# -- managers and employees with client access ------------------------------------------------


@team_router.get(
    "",
    response_model=CalendarListResponse,
    summary="Content calendars of the clients I have access to",
    responses=ERRORS,
)
def team_list(
    context: AuthenticatedContext,
    client_id: UUID | None = Query(None),
    start: date | None = Query(None),
    end: date | None = Query(None),
) -> CalendarListResponse:
    return calendar_service.staff_list(context, client_id, start, end)


@team_router.get(
    "/services",
    response_model=list[CalendarServiceOption],
    summary="Services I can pick for a client's video",
    responses=ERRORS,
)
def team_services(
    context: AuthenticatedContext, client_id: UUID = Query(...)
) -> list[CalendarServiceOption]:
    return calendar_service.staff_services(context, client_id)


@team_router.post(
    "",
    response_model=CalendarEntryResponse,
    status_code=201,
    summary="Add a video to a client's calendar (Create access); the ticket is mine",
    responses=ERRORS,
)
def team_create(
    request: CalendarEntryCreate, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.staff_create(context, request)


# -- client ----------------------------------------------------------------------------------


@client_router.get(
    "", response_model=CalendarListResponse, summary="My calendar entries", responses=ERRORS
)
def client_list(
    context: AuthenticatedContext,
    start: date | None = Query(None),
    end: date | None = Query(None),
) -> CalendarListResponse:
    return calendar_service.client_list(context, start, end)


@client_router.get(
    "/services",
    response_model=list[CalendarServiceOption],
    summary="Services I can pick for a video",
    responses=ERRORS,
)
def client_services(context: AuthenticatedContext) -> list[CalendarServiceOption]:
    return calendar_service.client_services(context)


@client_router.post(
    "",
    response_model=CalendarEntryResponse,
    status_code=201,
    summary="Add an entry to my calendar",
    responses=ERRORS,
)
def client_create(
    request: CalendarEntryCreate, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.client_create(context, request)


@client_router.patch(
    "/recording", status_code=204, summary="Set recording status for my videos", responses=ERRORS
)
def client_recording(request: CalendarRecordingUpdate, context: AuthenticatedContext) -> Response:
    calendar_service.update_recording(context, request)
    return Response(status_code=204)


@client_router.patch(
    "/{entry_id}",
    response_model=CalendarEntryResponse,
    summary="Change my entry or tick progress",
    responses=ERRORS,
)
def client_update(
    entry_id: UUID, request: CalendarEntryUpdate, context: AuthenticatedContext
) -> CalendarEntryResponse:
    return calendar_service.client_update(context, entry_id, request)


@client_router.delete("/{entry_id}", status_code=204, summary="Delete my entry", responses=ERRORS)
def client_delete(entry_id: UUID, context: AuthenticatedContext) -> Response:
    calendar_service.client_delete(context, entry_id)
    return Response(status_code=204)


# -- script file (same rules for both, checked in the service) -------------------------------


def _script_routes(target: APIRouter) -> None:
    @target.post(
        "/{entry_id}/script",
        response_model=CalendarEntryResponse,
        summary="Upload or replace the script file",
        responses=ERRORS,
    )
    def upload_script(
        entry_id: UUID, context: AuthenticatedContext, file: UploadFile = File(...)
    ) -> CalendarEntryResponse:
        return calendar_service.upload_script(context, entry_id, file)

    @target.get("/{entry_id}/script", summary="Download the script file", responses=ERRORS)
    def download_script(entry_id: UUID, context: AuthenticatedContext) -> FileResponse:
        path, name, mime = calendar_service.script_file(context, entry_id)
        return FileResponse(path, media_type=mime, filename=name)

    @target.delete(
        "/{entry_id}/script",
        response_model=CalendarEntryResponse,
        summary="Remove the script file",
        responses=ERRORS,
    )
    def delete_script(entry_id: UUID, context: AuthenticatedContext) -> CalendarEntryResponse:
        return calendar_service.delete_script(context, entry_id)


_script_routes(router)
_script_routes(client_router)


# -- managers and employees (owner request 2026-11-14) ---------------------------------------


@staff_router.get(
    "", response_model=StaffCalendarResponse, summary="My tasks and content plan", responses=ERRORS
)
def staff_calendar(
    context: AuthenticatedContext, start: date = Query(...), end: date = Query(...)
) -> StaffCalendarResponse:
    return calendar_service.staff_calendar(context, start, end)
