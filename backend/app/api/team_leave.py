from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query

from app.middleware.authentication import AuthenticatedContext
from app.schemas.team_leave import (
    LeaveCreate,
    LeaveRequest,
    LeaveReview,
    MyLeave,
    PersonAvailability,
    TeamLeaveCalendar,
)
from app.services.team_leave_service import team_leave_service

router = APIRouter(prefix="/company/leave", tags=["team-leave"])


@router.get("/me", response_model=MyLeave, summary="My leave requests and company workweek")
def my_leave(
    context: AuthenticatedContext,
    offset: int = Query(default=0, ge=0, le=1_000_000),
    limit: int = Query(default=50, ge=1, le=100),
) -> MyLeave:
    return team_leave_service.mine(context, offset, limit)


@router.post("/me", response_model=LeaveRequest, status_code=201, summary="Request time off")
def create_leave(context: AuthenticatedContext, request: LeaveCreate) -> LeaveRequest:
    return team_leave_service.create(context, request)


@router.get(
    "/calendar", response_model=TeamLeaveCalendar, summary="Team availability and leave queue"
)
def calendar(
    context: AuthenticatedContext, start: date | None = None, end: date | None = None
) -> TeamLeaveCalendar:
    return team_leave_service.calendar(context, start, end)


@router.patch(
    "/requests/{request_id}", response_model=LeaveRequest, summary="Review a leave request"
)
def review_leave(
    context: AuthenticatedContext, request_id: UUID, request: LeaveReview
) -> LeaveRequest:
    return team_leave_service.decide(context, request_id, request)


@router.get(
    "/availability", response_model=PersonAvailability, summary="An assignee's availability"
)
def availability(context: AuthenticatedContext, user_id: UUID, date: date) -> PersonAvailability:
    return team_leave_service.availability(context, user_id, date)
