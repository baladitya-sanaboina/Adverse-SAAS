"""Personal task activity derived from actor-attributed status history."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from app.database.connectivity import database_pool
from app.repositories.team_leave_repository import team_leave_repository
from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError
from app.services.task_service import TaskService

DayKind = Literal["WORKDAY", "OFF", "LEAVE", "FUTURE"]
ONE_DAY = timedelta(days=1)
_ACTIVITY_FROM = """
    FROM task_status_history h
    JOIN tasks t ON t.company_id = h.company_id AND t.id = h.task_id
    WHERE h.company_id = %(company)s AND h.actor_id = %(actor)s
        AND (h.from_status IS NOT NULL OR t.source <> 'IMPORT')
        AND (
            (h.from_status IS DISTINCT FROM h.to_status AND (
                h.to_status IN ('IN_PROGRESS', 'SUBMITTED', 'COMPLETED')
                OR (%(admin)s AND h.to_status IN ('ASSIGNED', 'APPROVED'))
            ))
            OR (%(admin)s AND h.from_status = h.to_status
                AND h.note LIKE 'Reassigned from %%')
        )
"""
_ACTIVITY_DAY = "(h.created_at AT TIME ZONE 'UTC' AT TIME ZONE %(zone)s)::date"


class ActivityTask(BaseModel):
    id: UUID | None = None
    title: str | None = None
    actions: list[str]


class ActivityDay(BaseModel):
    day: date
    kind: DayKind
    tasks: list[ActivityTask]


class WeekActivityDay(BaseModel):
    day: date
    kind: DayKind
    task_count: int


class WeekActivity(BaseModel):
    start: date
    end: date
    task_count: int
    active_days: int
    days: list[WeekActivityDay]


class WorkActivity(BaseModel):
    today: date
    month: date
    active: bool
    streak: int
    week: WeekActivity | None = None
    days: list[ActivityDay] = Field(default_factory=list)


def _utc_boundary(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, zone).astimezone(timezone.utc).replace(tzinfo=None)


def _worked_dates(company_id: UUID, actor: UUID, admin: bool, zone: ZoneInfo) -> set[date]:
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT {_ACTIVITY_DAY} {_ACTIVITY_FROM}",
            {"company": company_id, "actor": actor, "admin": admin, "zone": zone.key},
        )
        return {row[0] for row in cursor.fetchall()}


def _current_streak(
    today: date,
    worked: set[date],
    day_kind: Callable[[date], DayKind],
    leave_ranges: list[tuple[date, date]],
) -> int:
    if not worked:
        return 0
    earliest = min(worked)
    day = today if day_kind(today) == "WORKDAY" and today in worked else today - ONE_DAY
    count = 0
    while day >= earliest:
        if day_kind(day) != "WORKDAY":
            leave_start = next((start for start, end in leave_ranges if start <= day <= end), None)
            day = (leave_start or day) - ONE_DAY
            continue
        if day not in worked:
            break
        count += 1
        day -= ONE_DAY
    return count


def _task_actions(
    company_id: UUID,
    actor: UUID,
    admin: bool,
    zone: ZoneInfo,
    start: date,
    end: date,
) -> dict[date, dict[UUID, ActivityTask]]:
    grouped: dict[date, dict[UUID, ActivityTask]] = defaultdict(dict)
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT {_ACTIVITY_DAY},
                   h.task_id,
                   CASE WHEN %(admin)s OR t.assignee_user_id = %(actor)s
                             OR t.monitor_user_id = %(actor)s THEN t.title END,
                   CASE
                       WHEN h.from_status = h.to_status THEN 'Reassigned'
                       WHEN h.to_status = 'IN_PROGRESS' THEN 'Started'
                       WHEN h.to_status = 'SUBMITTED' AND h.from_status = 'REVIEW' THEN 'Resubmitted'
                       WHEN h.to_status = 'SUBMITTED' THEN 'Submitted'
                       WHEN h.to_status = 'COMPLETED' THEN 'Completed'
                       WHEN h.to_status = 'APPROVED' THEN 'Approved'
                       ELSE 'Assigned'
                   END
            {_ACTIVITY_FROM}
                AND h.created_at >= %(start)s AND h.created_at < %(end)s
            ORDER BY h.created_at, h.id
            """,
            {
                "company": company_id,
                "actor": actor,
                "admin": admin,
                "zone": zone.key,
                "start": _utc_boundary(start, zone),
                "end": _utc_boundary(end, zone),
            },
        )
        for day, task_id, title, action in cursor.fetchall():
            task = grouped[day].get(task_id)
            if task is None:
                task = ActivityTask(
                    id=task_id if title is not None else None, title=title, actions=[]
                )
                grouped[day][task_id] = task
            if action not in task.actions:
                task.actions.append(action)
    return dict(grouped)


def _summarize_week(
    start: date,
    entries: dict[date, dict[UUID, ActivityTask]],
    day_kind: Callable[[date], DayKind],
) -> WeekActivity:
    tasks: set[UUID] = set()
    days: list[WeekActivityDay] = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        tasks_on_day = entries.get(day, {})
        tasks.update(tasks_on_day)
        days.append(WeekActivityDay(day=day, kind=day_kind(day), task_count=len(tasks_on_day)))
    return WeekActivity(
        start=start,
        end=days[-1].day,
        task_count=len(tasks),
        active_days=sum(day.task_count > 0 for day in days),
        days=days,
    )


def my_work_activity(
    context: AuthContext, month: date | None, *, admin: bool, summary: bool
) -> WorkActivity:
    company_id = TaskService._admin(context, "VIEW") if admin else TaskService._worker(context)[0]
    if month is not None and month.year < 2:
        raise AuthenticationError(422, "ACTIVITY_MONTH_INVALID", "Choose a valid activity month.")
    schedule = team_leave_repository.work_schedule(company_id)
    try:
        zone = ZoneInfo(schedule.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        zone = ZoneInfo("UTC")

    today = datetime.now(zone).date()
    selected = min((month or today).replace(day=1), today.replace(day=1))
    leave_ranges = team_leave_repository.approved_full_day_ranges(
        company_id, context.user_id, date.min, today
    )

    def day_kind(day: date) -> DayKind:
        if day > today:
            return "FUTURE"
        if not schedule.is_working_day(day):
            return "OFF"
        if any(start <= day <= end for start, end in leave_ranges):
            return "LEAVE"
        return "WORKDAY"

    worked = _worked_dates(company_id, context.user_id, admin, zone)
    streak = _current_streak(today, worked, day_kind, leave_ranges)
    if summary:
        return WorkActivity(today=today, month=selected, active=streak > 0, streak=streak)

    days_in_month = monthrange(selected.year, selected.month)[1]
    end = min(selected + timedelta(days=days_in_month), today + ONE_DAY)
    week_start = today - timedelta(days=today.weekday())
    if selected == today.replace(day=1):
        entries = _task_actions(
            company_id, context.user_id, admin, zone, min(selected, week_start), end
        )
        week_entries = entries
    else:
        entries = _task_actions(company_id, context.user_id, admin, zone, selected, end)
        week_entries = _task_actions(
            company_id, context.user_id, admin, zone, week_start, today + ONE_DAY
        )
    days = []
    for offset in range(days_in_month):
        day = selected + timedelta(days=offset)
        days.append(
            ActivityDay(day=day, kind=day_kind(day), tasks=list(entries.get(day, {}).values()))
        )
    return WorkActivity(
        today=today,
        month=selected,
        active=streak > 0,
        streak=streak,
        week=_summarize_week(week_start, week_entries, day_kind),
        days=days,
    )
