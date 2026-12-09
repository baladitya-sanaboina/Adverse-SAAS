from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

LeaveDuration = Literal["FULL_DAY", "FIRST_HALF", "SECOND_HALF"]
LeaveStatus = Literal["PENDING", "APPROVED", "REJECTED"]
LeaveDecision = Literal["APPROVED", "REJECTED"]
AvailabilityStatus = Literal["AVAILABLE", "OFF", "FULL_DAY", "FIRST_HALF", "SECOND_HALF"]
MAX_LEAVE_DAYS = 366


class LeaveCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    start_date: date
    end_date: date
    duration: LeaveDuration
    reason: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("The end date must be on or after the start date.")
        if self.duration != "FULL_DAY" and self.end_date != self.start_date:
            raise ValueError("A half-day request must be for a single date.")
        if (self.end_date - self.start_date).days >= MAX_LEAVE_DAYS:
            raise ValueError(f"A leave request can cover up to {MAX_LEAVE_DAYS} days.")
        return self


class LeaveReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: LeaveDecision
    decision_note: str = Field(default="", max_length=500)


class LeaveRequest(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    start_date: date
    end_date: date
    duration: LeaveDuration
    status: LeaveStatus
    reason: str
    decision_note: str
    created_at: datetime
    decided_at: datetime | None


class LeaveSchedule(BaseModel):
    today: date
    timezone: str
    working_days: tuple[str, ...]


class MyLeave(LeaveSchedule):
    requests: list[LeaveRequest]
    total: int


class LeavePerson(BaseModel):
    user_id: UUID
    name: str
    code: str
    role: Literal["MANAGER", "EMPLOYEE"]


class TeamLeaveCalendar(LeaveSchedule):
    start: date
    end: date
    people: list[LeavePerson]
    requests: list[LeaveRequest]
    pending_requests: list[LeaveRequest]


class PersonAvailability(BaseModel):
    user_id: UUID
    date: date
    status: AvailabilityStatus
