"""The Admin's Earnings page (owner request 2026-11-28): for every approved video, what the
client pays for it, the commission the manager who made it earns, and what the Admin keeps.

Work only (owner decision 2026-12-02): salaries, manager top-ups and client payments are money
moving in and out, shown on the Dashboard, not here.
- Manager: earns the commission on each video.
- Employee: on a monthly salary, so no commission; the whole video counts for the Admin.
- Admin: the whole video is the Admin's.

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
from app.schemas.production import (
    PeriodResponse,
    TeamEarningLine,
    TeamEarningPerson,
    TeamEarningPoint,
    TeamEarningsResponse,
)
from app.services.production_rules import money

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


def _commission(row: TeamWorkRow) -> Decimal:
    return Decimal(row.commission) if row.person_role == "MANAGER" else ZERO


def build_team_earnings(
    *,
    period: PeriodResponse,
    currency: str,
    rows: Sequence[TeamWorkRow],
    today: date,
    bucket: Bucket | None = None,
) -> TeamEarningsResponse:
    """`bucket`: group the graph by day, week or month (owner request 2026-11-29); by default
    by day up to a month, by week up to half a year, else by month."""
    # An "all time" view starts at the first video; nothing is counted after today.
    start = period.start or min((row.day for row in rows), default=today)
    end = max(start, min(period.end or today, today))

    tallies: dict[UUID | None, _Tally] = {}
    for row in rows:
        tally = tallies.setdefault(
            row.person_id, _Tally(row.person_name or "Not assigned", _role(row.person_role))
        )
        tally.videos += 1
        tally.value += Decimal(row.value)
        tally.commission += _commission(row)

    people: list[TeamEarningPerson] = []
    for key, tally in tallies.items():
        value = money(tally.value)
        pay = money(tally.commission)
        people.append(
            TeamEarningPerson(
                id=key,
                name=tally.name,
                role=tally.role,
                videos=tally.videos,
                value=value,
                pay=pay,
                pay_kind=(
                    "COMMISSION"
                    if tally.role == "MANAGER"
                    else "SALARY" if tally.role == "EMPLOYEE" else "NONE"
                ),
                profit=value - pay,
            )
        )
    order = {"ADMIN": 0, "MANAGER": 1, "EMPLOYEE": 2, "NONE": 3}
    people.sort(key=lambda item: (order[item.role], -item.value, item.name))

    # The graph: what came in, the managers' commission and what the Admin kept.
    bucket = bucket or _bucket_for(start, end)
    points: list[TeamEarningPoint] = []
    at = _bucket_start(bucket, start)
    while at <= end and len(points) < 400:
        following = _next(bucket, at)
        inside = [row for row in rows if at <= row.day < following]
        value = sum((Decimal(row.value) for row in inside), ZERO)
        pay = sum((_commission(row) for row in inside), ZERO)
        points.append(
            TeamEarningPoint(
                start=at, value=money(value), pay=money(pay), profit=money(value - pay)
            )
        )
        at = following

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
            pay=money(row.commission) if row.person_role == "MANAGER" else None,
            profit=money(Decimal(row.value) - _commission(row)),
        )
        for row in rows
    ]
    value = sum((item.value for item in people), ZERO)
    commission = sum((item.pay for item in people), ZERO)
    own = [item for item in people if item.role == "ADMIN"]
    return TeamEarningsResponse(
        period=PeriodResponse(period=period.period, start=start, end=end),
        currency=currency,
        bucket=bucket,
        videos=len(rows),
        value=money(value),
        team_pay=money(commission),
        profit=money(value - commission),
        own_work=money(sum((item.value for item in own), ZERO)),
        own_videos=sum(item.videos for item in own),
        people=people,
        points=points,
        lines=lines,
    )
