from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from app.api.applications import APPLICATION_FORM_PATH, PUBLIC_APPLICATIONS_PATH
from app.core.settings import settings
from app.middleware.authentication import AuthenticatedContext
from app.repositories.careers_repository import CareerRepository
from app.schemas.applications import ApplicationReceipt, CareerApplicationSubmission
from app.schemas.careers import (
    CareerOpening,
    CareerOpeningFields,
    PublicCareerOpening,
    PublicCareerOpenings,
    StaffCareerOpening,
)
from app.services import realtime
from app.services.application_service import application_service

ADMIN_CAREERS_PATH = "/company/careers/openings"
PUBLIC_CAREERS_PATH = "/public/careers/openings"

router = APIRouter(prefix=ADMIN_CAREERS_PATH, tags=["careers"])
public_router = APIRouter(prefix=PUBLIC_CAREERS_PATH, tags=["careers"])
staff_router = APIRouter(prefix="/workspace/careers/openings", tags=["careers"])
repository = CareerRepository()


@public_router.get("", summary="Live public job openings")
def public_openings(response: Response) -> PublicCareerOpenings:
    response.headers["Cache-Control"] = "no-store"
    _, company_id = application_service.hiring_owner()
    return PublicCareerOpenings(
        items=[
            PublicCareerOpening(
                **opening.model_dump(),
                application_endpoint=settings.api_prefix
                + (
                    PUBLIC_APPLICATIONS_PATH
                    if opening.application_form == "video_editor"
                    else f"{PUBLIC_CAREERS_PATH}/{opening.id}/applications"
                ),
                application_form_url=(
                    settings.api_prefix + APPLICATION_FORM_PATH
                    if opening.application_form == "video_editor"
                    else None
                ),
            )
            for opening in repository.list_public(company_id)
        ]
    )


@public_router.get("/events", summary="Stream public job opening changes")
async def openings_events(request: Request) -> StreamingResponse:
    return StreamingResponse(
        realtime.stream_careers(request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@public_router.post("/{opening_id}/applications", status_code=201, summary="Apply for an opening")
def submit_opening_application(
    opening_id: UUID, body: CareerApplicationSubmission, response: Response
) -> ApplicationReceipt:
    response.headers["Cache-Control"] = "no-store"
    return application_service.submit_for_opening(opening_id, body)


@router.get("", summary="List job openings and application counts")
def admin_openings(context: AuthenticatedContext, response: Response) -> list[StaffCareerOpening]:
    response.headers["Cache-Control"] = "private, no-store"
    return repository.list_staff(application_service.admin_company(context))


@staff_router.get("", summary="List job openings for authorized staff")
def staff_openings(context: AuthenticatedContext, response: Response) -> list[StaffCareerOpening]:
    response.headers["Cache-Control"] = "private, no-store"
    return repository.list_staff(application_service.staff_company(context, ("VIEW", "MANAGE")))


@router.post("", status_code=201, summary="Create a job opening")
def create_opening(body: CareerOpeningFields, context: AuthenticatedContext) -> CareerOpening:
    opening = repository.create(application_service.admin_company(context), body)
    realtime.publish_careers_update()
    return opening


@router.put("/{opening_id}", summary="Update a job opening")
def update_opening(
    opening_id: UUID, body: CareerOpeningFields, context: AuthenticatedContext
) -> CareerOpening:
    opening = repository.update(application_service.admin_company(context), opening_id, body)
    if opening is None:
        raise HTTPException(404, "This opening is no longer available.")
    realtime.publish_careers_update()
    return opening


@router.delete("/{opening_id}", status_code=204, summary="Delete a job opening")
def delete_opening(opening_id: UUID, context: AuthenticatedContext) -> None:
    if not repository.delete(application_service.admin_company(context), opening_id):
        raise HTTPException(404, "This opening is no longer available.")
    realtime.publish_careers_update()
