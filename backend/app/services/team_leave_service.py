from datetime import date, timedelta
from uuid import UUID

from app.repositories.task_repository import TaskRepository
from app.repositories.team_leave_repository import (
    LeaveAlreadyDecided,
    OverlappingLeave,
    TeamLeaveRepository,
    team_leave_repository,
)
from app.schemas.authentication import AuthContext
from app.schemas.team_leave import (
    LeaveCreate,
    LeavePerson,
    LeaveRequest,
    LeaveReview,
    MyLeave,
    PersonAvailability,
    TeamLeaveCalendar,
)
from app.services import realtime
from app.services.authentication_service import AuthenticationError
from app.services.notification_service import notification_service

_TEAM_ROLES = ("COMPANY_MANAGER", "COMPANY_EMPLOYEE")


class TeamLeaveService:
    def __init__(
        self,
        repository: TeamLeaveRepository = team_leave_repository,
        tasks: TaskRepository | None = None,
    ) -> None:
        self.repository = repository
        self.tasks = tasks or TaskRepository()

    @staticmethod
    def _require_role(context: AuthContext, roles: tuple[str, ...]) -> UUID:
        if context.company_id is None or context.role not in roles:
            raise AuthenticationError(
                403, "LEAVE_ACCESS_DENIED", "You do not have access to this leave page."
            )
        return context.company_id

    def mine(self, context: AuthContext, offset: int, limit: int) -> MyLeave:
        company_id = self._require_role(context, _TEAM_ROLES)
        schedule = self.repository.work_schedule(company_id)
        rows, total = self.repository.my_requests(company_id, context.user_id, offset, limit)
        return MyLeave(
            today=schedule.today(),
            timezone=schedule.timezone,
            working_days=schedule.working_days,
            requests=[LeaveRequest.model_validate(row) for row in rows],
            total=total,
        )

    def create(self, context: AuthContext, request: LeaveCreate) -> LeaveRequest:
        company_id = self._require_role(context, _TEAM_ROLES)
        schedule = self.repository.work_schedule(company_id)
        if not any(
            schedule.is_working_day(request.start_date + timedelta(days=offset))
            for offset in range(min(7, (request.end_date - request.start_date).days + 1))
        ):
            raise AuthenticationError(
                422, "LEAVE_NONWORKING_DATES", "Choose a range that includes a company working day."
            )
        try:
            row = self.repository.create(company_id, context.user_id, request)
        except OverlappingLeave as error:
            raise AuthenticationError(
                409,
                "LEAVE_OVERLAPS",
                "You already have a pending or approved leave request for these dates.",
            ) from error
        if row is None:
            raise AuthenticationError(
                403, "LEAVE_ACCESS_DENIED", "You do not have access to request leave."
            )
        realtime.publish(notification_service.admins(company_id), "leave.changed", {})
        return LeaveRequest.model_validate(row)

    def calendar(
        self, context: AuthContext, start: date | None, end: date | None
    ) -> TeamLeaveCalendar:
        company_id = self._require_role(context, ("COMPANY_ADMIN",))
        schedule = self.repository.work_schedule(company_id)
        today = schedule.today()
        if start is None and end is None:
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=27)
        if start is None or end is None or end < start or (end - start).days >= 90:
            raise AuthenticationError(
                422, "LEAVE_RANGE_INVALID", "Choose a calendar range from 1 to 90 days."
            )
        people = [
            LeavePerson(
                user_id=person.id,
                name=person.name,
                code=person.code,
                role="MANAGER" if person.role == "MANAGER" else "EMPLOYEE",
            )
            for person in self.tasks.list_people(company_id)
        ]
        rows = [
            LeaveRequest.model_validate(row)
            for row in self.repository.calendar_requests(company_id, start, end)
        ]
        return TeamLeaveCalendar(
            start=start,
            end=end,
            today=today,
            timezone=schedule.timezone,
            working_days=schedule.working_days,
            people=people,
            requests=[row for row in rows if row.start_date <= end and row.end_date >= start],
            pending_requests=[row for row in rows if row.status == "PENDING"],
        )

    def decide(self, context: AuthContext, request_id: UUID, review: LeaveReview) -> LeaveRequest:
        company_id = self._require_role(context, ("COMPANY_ADMIN",))
        try:
            row = self.repository.decide(company_id, request_id, context.user_id, review)
        except LeaveAlreadyDecided as error:
            raise AuthenticationError(
                409, "LEAVE_ALREADY_DECIDED", "This leave request has already been reviewed."
            ) from error
        if row is None:
            raise AuthenticationError(404, "LEAVE_NOT_FOUND", "The leave request was not found.")
        realtime.publish(
            [row.user_id, *notification_service.admins(company_id)], "leave.changed", {}
        )
        return LeaveRequest.model_validate(row)

    def availability(self, context: AuthContext, user_id: UUID, day: date) -> PersonAvailability:
        company_id = self._require_role(context, ("COMPANY_ADMIN",))
        if self.tasks.get_assignee(company_id, user_id) is None:
            raise AuthenticationError(404, "PERSON_NOT_FOUND", "This team member was not found.")
        schedule = self.repository.work_schedule(company_id)
        if not schedule.is_working_day(day):
            return PersonAvailability(user_id=user_id, date=day, status="OFF")
        leave = self.repository.approved_on(company_id, user_id, day)
        return PersonAvailability(user_id=user_id, date=day, status=leave or "AVAILABLE")


team_leave_service = TeamLeaveService()
