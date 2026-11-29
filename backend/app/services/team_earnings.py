"""The Admin's Earnings page (owner request 2026-11-28): for every approved video, what the
client pays, what the person who made it is paid, and what the Admin keeps.

- Manager: paid the commission on each video.
- Employee: paid a monthly salary, counted here for the days of the period (up to today).
- Admin: paid nothing, so the whole video is profit.

Pure calculation over rows the repository already loaded, so it is easy to test.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from app.repositories.finance_repository import TeamWorkRow
from app.repositories.task_repository import PersonRow
from app.schemas.production import (
    PeriodResponse,
    TeamEarningLine,
    TeamEarningPerson,
    TeamEarningPoint,
    TeamEarningsResponse,
)
from app.services.production_rules import SalaryRate, money, salary_cost_in_range

ZERO = Decimal("0")
Bucket = Literal["day", "week", "month"]
Role = Literal["ADMIN", "MANAGER", "EMPLOYEE", "NONE"]


@dataclass
class _Tally:
    name: str
    role: Role
    videos: int = 0
    value: Decimal = field(default=ZERO)
    commission: Decimal = field(default=ZERO)


def _bucket_for(start: date, end: date) -> Bucket:
    days = (end - start).days + 1
    return "day" if days <= 31 else "week" if days <= 182 else "month"


def _bucket_start(bucket: Bucket, day: date) -> date:
    if bucket == "day":
        return day
    if bucket == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1)


def _next(bucket: Bucket, start: date) -> date:
    if bucket == "day":
        return start + timedelta(days=1)
    if bucket == "week":
        return start + timedelta(days=7)
    return (start.replace(day=28) + timedelta(days=4)).replace(day=1)


def _role(value: str | None) -> Role:
    return value if value in ("ADMIN", "MANAGER", "EMPLOYEE") else "NONE"  # type: ignore[return-value]


def build_team_earnings(
    *,
    period: PeriodResponse,
    currency: str,
    rows: Sequence[TeamWorkRow],
    staff: Sequence[PersonRow],
    salaries: dict[UUID, list[SalaryRate]],
    today: date,
    bucket: Bucket | None = None,
) -> TeamEarningsResponse:
    """`bucket`: group the graph by day, week or month (owner request 2026-11-29); by default
    by day up to a month, by week up to half a year, else by month."""
    # The range the money is counted over: an "all time" view starts at the first video, and
    # salaries are never counted for days that have not happened yet.
    start = period.start or min((row.day for row in rows), default=today)
    end = max(start, min(period.end or today, today))

    def salary(user_id: UUID, from_day: date, to_day: date) -> Decimal:
        rates = salaries.get(user_id)
        if not rates or to_day < from_day:
            return ZERO
        return salary_cost_in_range(rates, from_day, to_day)

    # Everyone with approved work, plus salaried employees who cost money in the period.
    tallies: dict[UUID | None, _Tally] = {}
    for row in rows:
        tally = tallies.setdefault(
            row.person_id, _Tally(row.person_name or "Not assigned", _role(row.person_role))
        )
        tally.videos += 1
        tally.value += Decimal(row.value)
        if tally.role == "MANAGER":
            tally.commission += Decimal(row.commission)
    for member in staff:
        if member.role == "EMPLOYEE" and member.id not in tallies:
            if salary(member.id, start, end) > 0:
                tallies[member.id] = _Tally(member.name, "EMPLOYEE")

    people: list[TeamEarningPerson] = []
    for key, tally in tallies.items():
        value = money(tally.value)
        if tally.role == "MANAGER":
            pay, kind = money(tally.commission), "COMMISSION"
        elif tally.role == "EMPLOYEE" and key is not None:
            pay, kind = money(salary(key, start, end)), "SALARY"
        else:
            pay, kind = money(ZERO), "NONE"
        people.append(
            TeamEarningPerson(
                id=key,
                name=tally.name,
                role=tally.role,
                videos=tally.videos,
                value=value,
                pay=pay,
                pay_kind=kind,
                profit=value - pay,
            )
        )
    order = {"ADMIN": 0, "MANAGER": 1, "EMPLOYEE": 2, "NONE": 3}
    people.sort(key=lambda item: (order[item.role], -item.value, item.name))

    # The graph: what came in, what the team got and what the Admin kept, per day/week/month.
    bucket = bucket or _bucket_for(start, end)
    employees = [key for key, tally in tallies.items() if tally.role == "EMPLOYEE" and key]
    points: list[TeamEarningPoint] = []
    at = _bucket_start(bucket, start)
    while at <= end and len(points) < 400:
        following = _next(bucket, at)
        inside = [row for row in rows if at <= row.day < following]
        value = sum((Decimal(row.value) for row in inside), ZERO)
        pay = sum((Decimal(row.commission) for row in inside if row.person_role == "MANAGER"), ZERO)
        first, last = max(at, start), min(following - timedelta(days=1), end)
        pay += sum((salary(key, first, last) for key in employees if key), ZERO)
        points.append(
            TeamEarningPoint(
                start=at, value=money(value), pay=money(pay), profit=money(value - pay)
            )
        )
        at = following

    def line_pay(row: TeamWorkRow) -> Decimal | None:
        return money(row.commission) if row.person_role == "MANAGER" else None

    lines = [
        TeamEarningLine(
            task_id=row.task_id,
            code=f"TSK-{row.number:04d}",
            day=row.day,
            title=row.title,
            client_name=row.client_name,
            service_name=row.service_name,
            person_id=row.person_id,
            value=money(row.value),
            pay=line_pay(row),
            profit=money(Decimal(row.value) - (line_pay(row) or ZERO)),
        )
        for row in rows
    ]
    value = sum((item.value for item in people), ZERO)
    team_pay = sum((item.pay for item in people), ZERO)
    own = [item for item in people if item.role == "ADMIN"]
    return TeamEarningsResponse(
        period=PeriodResponse(period=period.period, start=start, end=end),
        currency=currency,
        bucket=bucket,
        videos=len(rows),
        value=money(value),
        team_pay=money(team_pay),
        profit=money(value - team_pay),
        own_work=money(sum((item.value for item in own), ZERO)),
        own_videos=sum(item.videos for item in own),
        people=people,
        points=points,
        lines=lines,
    )
