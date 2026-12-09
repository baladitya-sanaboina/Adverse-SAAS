from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse

from app.middleware.authentication import AuthenticatedContext
from app.schemas.applications import (
    ApplicationFilters,
    ApplicationList,
    ApplicationReceipt,
    ApplicationStageUpdate,
    HiringApplication,
    VideoEditorSubmission,
)
from app.services.application_service import application_service

APPLICATION_FORM_PATH = "/public/video-editor-application-form"
PUBLIC_APPLICATIONS_PATH = "/public/video-editor-applications"
ADMIN_APPLICATIONS_PATH = "/company/applications"
STAFF_APPLICATIONS_PATH = "/workspace/applications"
APPLICATION_FORM = Path(__file__).resolve().parents[3] / "Refactor" / "Video Editor.html"

router = APIRouter(prefix=ADMIN_APPLICATIONS_PATH, tags=["applications"])
public_router = APIRouter(tags=["applications"])
staff_router = APIRouter(prefix=STAFF_APPLICATIONS_PATH, tags=["applications"])


@public_router.get(
    APPLICATION_FORM_PATH,
    response_class=FileResponse,
    include_in_schema=False,
)
@public_router.head(
    APPLICATION_FORM_PATH,
    response_class=FileResponse,
    include_in_schema=False,
)
def show_application_form() -> FileResponse:
    if not APPLICATION_FORM.is_file():
        raise HTTPException(404, "The Video Editor application form is unavailable.")
    return FileResponse(
        APPLICATION_FORM,
        media_type="text/html",
        headers={"Cache-Control": "no-cache"},
    )


@public_router.post(
    PUBLIC_APPLICATIONS_PATH,
    response_model=ApplicationReceipt,
    status_code=201,
    summary="Submit a Video Editor application",
)
def submit_application(body: VideoEditorSubmission, response: Response) -> ApplicationReceipt:
    response.headers["Cache-Control"] = "no-store"
    return application_service.submit(body)


@router.get("", response_model=ApplicationList, summary="List hiring applications")
def list_applications(
    context: AuthenticatedContext,
    filters: Annotated[ApplicationFilters, Query()],
    response: Response,
) -> ApplicationList:
    response.headers["Cache-Control"] = "no-store"
    return application_service.list_for_admin(context, filters)


@router.delete("/{application_id}", status_code=204, summary="Delete a hiring application")
def delete_application(application_id: UUID, context: AuthenticatedContext) -> Response:
    application_service.delete_for_admin(context, application_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/{application_id}", summary="Get a hiring application")
def get_application(
    application_id: UUID, context: AuthenticatedContext, response: Response
) -> HiringApplication:
    response.headers["Cache-Control"] = "private, no-store"
    return application_service.get_for_admin(context, application_id)


@router.patch("/{application_id}", summary="Change a hiring application's stage")
def update_application_stage(
    application_id: UUID,
    body: ApplicationStageUpdate,
    context: AuthenticatedContext,
    response: Response,
) -> HiringApplication:
    response.headers["Cache-Control"] = "private, no-store"
    return application_service.update_stage_for_admin(context, application_id, body)


@staff_router.get(
    "", response_model=ApplicationList, summary="Applications for a manager or employee"
)
def list_staff_applications(
    context: AuthenticatedContext,
    filters: Annotated[ApplicationFilters, Query()],
    response: Response,
) -> ApplicationList:
    response.headers["Cache-Control"] = "no-store"
    return application_service.list_for_staff(context, filters)


@staff_router.delete("/{application_id}", status_code=204, summary="Delete an application (Manage)")
def delete_staff_application(application_id: UUID, context: AuthenticatedContext) -> Response:
    application_service.delete_for_staff(context, application_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@staff_router.patch("/{application_id}", summary="Change an application stage (Manage)")
def update_staff_application_stage(
    application_id: UUID,
    body: ApplicationStageUpdate,
    context: AuthenticatedContext,
    response: Response,
) -> HiringApplication:
    response.headers["Cache-Control"] = "private, no-store"
    return application_service.update_stage_for_staff(context, application_id, body)
