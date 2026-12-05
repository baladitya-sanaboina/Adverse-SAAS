"""Responses for the money-first dashboards (owner request 2026-12-05).

The Admin schemas carry client prices, revenue and margin and are served only to the Company
Admin. The worker schema (MyPerformanceResponse) has counts and days only, never money.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.production import Money, NamedRef, PeriodResponse, PersonRef


class MoneySeriesDay(BaseModel):
    day: date
    received: Money
    delivered: Money
    salaries: Money
    topups: Money


class MoneySeriesResponse(BaseModel):
    """Money per day for the Admin's one money chart: in, delivered and out."""

    currency: str
    days: list[MoneySeriesDay]


class InsightsMoney(BaseModel):
    previous_team_cost: Money | None
    team_cost_change_pct: float | None
    previous_margin: Money | None
    margin_change_pct: float | None
    # All time: everything received from clients minus everything paid to the team.
    balance_all_time: Money
    # Client price of work not delivered yet.
    pipeline: Money
    pipeline_items: int
    monthly_target: Money | None
    # Received from clients in the current calendar month, against the target.
    target_progress: Money


class TopClientShare(BaseModel):
    client: NamedRef
    received: Money
    share_pct: float


class AgingBuckets(BaseModel):
    """Money still to collect, by how long ago the unpaid work was delivered."""

    days_0_30: Money
    days_31_60: Money
    days_60_plus: Money


class ClientInsight(BaseModel):
    client: NamedRef
    # All time, as on the payment sheets: budget = what the client paid, used = work billed.
    billed: Money
    received: Money
    due: Money
    budget_percent_used: float | None
    last_payment_on: date | None
    unpaid_invoices: int
    overdue_invoices: int
    oldest_due_days: int | None
    # In the chosen period, on the work side: client price minus manager commission.
    delivered: Money
    commission: Money
    profit: Money


class ServiceMargin(BaseModel):
    service: NamedRef
    items: int
    delivered: Money
    commission: Money
    margin: Money
    margin_pct: float | None


class PersonPerformance(BaseModel):
    person: PersonRef
    open_tasks: int
    delivered: int
    with_due: int
    on_time: int
    on_time_pct: float | None
    revisions: int
    avg_turnaround_days: float | None


class StageTime(BaseModel):
    status: str
    avg_hours: float | None
    moves: int
    waiting_now: int


class AdminInsightsResponse(BaseModel):
    period: PeriodResponse
    currency: str
    money: InsightsMoney
    top_client: TopClientShare | None
    aging: AgingBuckets
    clients: list[ClientInsight]
    services: list[ServiceMargin]
    people: list[PersonPerformance]
    stages: list[StageTime]
    bottleneck: str | None
    avg_turnaround_days: float | None


class MonthlyTargetResponse(BaseModel):
    monthly_target: Money | None


class MonthlyTargetRequest(BaseModel):
    # Empty (null) removes the target.
    monthly_target: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"))


class PerformanceNumbers(BaseModel):
    delivered: int
    with_due: int
    on_time: int
    on_time_pct: float | None
    revisions: int
    avg_turnaround_days: float | None


class MyPerformanceResponse(BaseModel):
    """A manager's or employee's own work numbers: this month and last month. No money."""

    this_month: PerformanceNumbers
    last_month: PerformanceNumbers
