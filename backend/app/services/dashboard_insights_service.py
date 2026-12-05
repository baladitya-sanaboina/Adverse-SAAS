"""Money-first dashboards (owner request 2026-12-05).

The Admin gets the money insights (served only to the Company Admin, like every finance
report); managers and employees get their own work numbers, which carry no money at all.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from app.repositories.dashboard_insights_repository import (
    BilledItemRow,
    DashboardInsightsRepository,
    PersonDeliveryRow,
)
from app.repositories.people_repository import profile_images
from app.schemas.authentication import AuthContext
from app.schemas.dashboard_insights import (
    AdminInsightsResponse,
    AgingBuckets,
    ClientInsight,
    InsightsMoney,
    MoneySeriesDay,
    MoneySeriesResponse,
    MonthlyTargetResponse,
    MyPerformanceResponse,
    PerformanceNumbers,
    PersonPerformance,
    ServiceMargin,
    StageTime,
    TopClientShare,
)
from app.schemas.production import NamedRef, PeriodQuery, PersonRef
from app.services.finance_service import FinanceService, finance_service
from app.services.production_rules import money, resolve_period

ZERO = Decimal("0.00")
STAGES = ("PENDING", "ASSIGNED", "IN_PROGRESS", "SUBMITTED", "REVIEW")


def change_pct(now: Decimal, before: Decimal | None) -> float | None:
    """Percent change against the previous period; None when there is nothing to compare."""
    if before is None or before == 0:
        return None
    return float((now - before) / abs(before) * 100)


def age_unpaid(
    due_by_client: dict[UUID, Decimal], items: Iterable[BilledItemRow], today: date
) -> tuple[AgingBuckets, dict[UUID, int]]:
    """Split what each client still owes by how old the unpaid work is.

    Payments cover the oldest work first, so the money still due belongs to the newest work:
    walk each client's billed items from newest to oldest until the due amount is used up.
    Returns the buckets and, per client, the age in days of the oldest unpaid work."""
    left = {client: amount for client, amount in due_by_client.items() if amount > 0}
    buckets = [ZERO, ZERO, ZERO]
    oldest: dict[UUID, int] = {}
    for item in items:  # newest first
        remaining = left.get(item.client_id)
        if not remaining:
            continue
        part = min(remaining, item.amount)
        if part <= 0:
            continue
        left[item.client_id] = remaining - part
        days = max((today - item.day).days, 0)
        buckets[0 if days <= 30 else 1 if days <= 60 else 2] += part
        oldest[item.client_id] = days
    # Due with no billed work behind it (should not happen) counts as the oldest bucket.
    for amount in left.values():
        if amount > 0:
            buckets[2] += amount
    return (
        AgingBuckets(
            days_0_30=money(buckets[0]),
            days_31_60=money(buckets[1]),
            days_60_plus=money(buckets[2]),
        ),
        oldest,
    )


def performance(row: PersonDeliveryRow | None, revisions: int) -> PerformanceNumbers:
    if row is None:
        return PerformanceNumbers(
            delivered=0,
            with_due=0,
            on_time=0,
            on_time_pct=None,
            revisions=revisions,
            avg_turnaround_days=None,
        )
    return PerformanceNumbers(
        delivered=row.delivered,
        with_due=row.with_due,
        on_time=row.on_time,
        on_time_pct=(row.on_time / row.with_due * 100) if row.with_due else None,
        revisions=revisions,
        avg_turnaround_days=row.turnaround_days,
    )


class DashboardInsightsService:
    def __init__(
        self,
        repository: DashboardInsightsRepository | None = None,
        finance: FinanceService | None = None,
    ):
        self.repository = repository or DashboardInsightsRepository()
        self.finance = finance or finance_service

    # -- Admin -------------------------------------------------------------------------------

    def money_series(self, context: AuthContext, years: int = 3) -> MoneySeriesResponse:
        company_id = self.finance._admin(context, "FINANCE", "VIEW")
        tz, today = self.finance._zone(company_id)
        since = date(today.year - years, 1, 1)
        return MoneySeriesResponse(
            currency=self.finance.repository.company_currency(company_id),
            days=[
                MoneySeriesDay(
                    day=row.day,
                    received=money(row.received),
                    delivered=money(row.delivered),
                    salaries=money(row.salaries),
                    topups=money(row.topups),
                )
                for row in self.repository.money_series(company_id, tz, since)
            ],
        )

    def get_target(self, context: AuthContext) -> MonthlyTargetResponse:
        company_id = self.finance._admin(context, "FINANCE", "VIEW")
        target = self.repository.monthly_target(company_id)
        return MonthlyTargetResponse(monthly_target=money(target) if target is not None else None)

    def set_target(self, context: AuthContext, target: Decimal | None) -> MonthlyTargetResponse:
        company_id = self.finance._admin(context, "FINANCE", "VIEW")
        value = money(target) if target is not None and target > 0 else None
        self.repository.set_monthly_target(company_id, value)
        return MonthlyTargetResponse(monthly_target=value)

    def admin_insights(self, context: AuthContext, query: PeriodQuery) -> AdminInsightsResponse:
        finance = self.finance
        company_id = finance._admin(context, "FINANCE", "VIEW")
        tz, today = finance._zone(company_id)
        start, end, period = finance._period(query, today)
        repo = finance.repository
        currency = repo.company_currency(company_id)

        # Money: change against the previous period for cost and margin too.
        received, _, salaries, topups = repo.cash_in_range(company_id, start, end)
        team_cost = money(salaries) + money(topups)
        margin = money(received) - team_cost
        previous_cost: Decimal | None = None
        previous_margin: Decimal | None = None
        previous = finance._previous_range(query.period, today, start, end)
        if previous is not None:
            p_in, _, p_salaries, p_topups = repo.cash_in_range(company_id, previous[0], previous[1])
            previous_cost = money(p_salaries) + money(p_topups)
            previous_margin = money(p_in) - previous_cost
        all_in, _, all_salaries, all_topups = repo.cash_in_range(company_id, None, None)
        pipeline, pipeline_items = self.repository.pipeline(company_id)
        month_start, month_end = resolve_period("this_month", today)
        month_in, _, _, _ = repo.cash_in_range(company_id, month_start, month_end)
        target = self.repository.monthly_target(company_id)

        # Clients: the sheet numbers (all time) with the period's work side.
        balances = repo.client_balances(company_id, tz, None, None)
        work = {row.id: row for row in self.repository.work_by_client(company_id, tz, start, end)}
        due = {
            row.client_id: max(money(row.billed_all_time) - money(row.received_all_time), ZERO)
            for row in balances
        }
        aging, oldest = age_unpaid(due, self.repository.billed_items(company_id, tz), today)
        clients: list[ClientInsight] = []
        for row in balances:
            billed, paid = money(row.billed_all_time), money(row.received_all_time)
            done = work.get(row.client_id)
            if billed <= 0 and paid <= 0 and done is None:
                continue
            delivered = money(done.delivered) if done else ZERO
            commission = money(done.commission) if done else ZERO
            clients.append(
                ClientInsight(
                    client=NamedRef(id=row.client_id, name=row.client_name, code=row.client_code),
                    billed=billed,
                    received=paid,
                    due=due[row.client_id],
                    budget_percent_used=float(billed / paid * 100) if paid > 0 else None,
                    last_payment_on=row.last_payment_on,
                    unpaid_invoices=row.unpaid_invoices,
                    overdue_invoices=row.overdue_invoices,
                    oldest_due_days=oldest.get(row.client_id),
                    delivered=delivered,
                    commission=commission,
                    profit=delivered - commission,
                )
            )
        clients.sort(key=lambda item: (-item.due, -item.overdue_invoices, item.client.name))

        received_by_client = self.repository.received_by_client(company_id, start, end)
        top_client = None
        total_in = sum(received_by_client.values(), Decimal(0))
        if total_in > 0:
            best_id, best = max(received_by_client.items(), key=lambda pair: pair[1])
            ref = next((row for row in balances if row.client_id == best_id), None)
            if ref is not None:
                top_client = TopClientShare(
                    client=NamedRef(id=best_id, name=ref.client_name, code=ref.client_code),
                    received=money(best),
                    share_pct=float(best / total_in * 100),
                )

        services = []
        for item in self.repository.work_by_service(company_id, tz, start, end):
            delivered, commission = money(item.delivered), money(item.commission)
            services.append(
                ServiceMargin(
                    service=NamedRef(id=item.id or company_id, name=item.name),
                    items=item.items,
                    delivered=delivered,
                    commission=commission,
                    margin=delivered - commission,
                    margin_pct=(
                        float((delivered - commission) / delivered * 100) if delivered > 0 else None
                    ),
                )
            )
        services.sort(key=lambda item: -item.delivered)

        # Team: managers and employees who are still active.
        people_rows = repo.people_work(company_id, tz, start, end)
        deliveries = {
            row.user_id: row
            for row in self.repository.deliveries_by_person(company_id, tz, start, end)
        }
        revisions = self.repository.revisions_by_person(company_id, tz, start, end)
        images = profile_images(company_id, (person.user_id for person in people_rows))
        people = []
        for person in people_rows:
            numbers = performance(deliveries.get(person.user_id), revisions.get(person.user_id, 0))
            people.append(
                PersonPerformance(
                    person=PersonRef(
                        id=person.user_id,
                        name=person.name,
                        role=person.role,
                        image_url=images.get(person.user_id),
                    ),
                    open_tasks=person.open_tasks,
                    **numbers.model_dump(),
                )
            )
        people.sort(key=lambda item: (-item.delivered, -item.open_tasks, item.person.name))

        waiting = repo.status_counts(company_id)
        times = {row.status: row for row in self.repository.stage_times(company_id, tz, start, end)}
        stages = [
            StageTime(
                status=status,
                avg_hours=times[status].avg_hours if status in times else None,
                moves=times[status].moves if status in times else 0,
                waiting_now=waiting.get(status, 0),
            )
            for status in STAGES
        ]
        timed = [stage for stage in stages if stage.avg_hours is not None and stage.moves > 0]
        bottleneck = max(timed, key=lambda stage: stage.avg_hours or 0).status if timed else None
        timed_rows = [row for row in deliveries.values() if row.turnaround_days is not None]
        counted = sum(row.delivered for row in timed_rows)
        turnaround = (
            sum((row.turnaround_days or 0) * row.delivered for row in timed_rows) / counted
            if counted
            else None
        )

        return AdminInsightsResponse(
            period=period,
            currency=currency,
            money=InsightsMoney(
                previous_team_cost=previous_cost,
                team_cost_change_pct=change_pct(team_cost, previous_cost),
                previous_margin=previous_margin,
                margin_change_pct=change_pct(margin, previous_margin),
                balance_all_time=money(all_in) - money(all_salaries) - money(all_topups),
                pipeline=money(pipeline),
                pipeline_items=pipeline_items,
                monthly_target=money(target) if target is not None else None,
                target_progress=money(month_in),
            ),
            top_client=top_client,
            aging=aging,
            clients=clients,
            services=services,
            people=people,
            stages=stages,
            bottleneck=bottleneck,
            avg_turnaround_days=turnaround,
        )

    # -- Managers and employees --------------------------------------------------------------

    def my_performance(self, context: AuthContext) -> MyPerformanceResponse:
        company_id, _ = self.finance._worker(context)
        tz, today = self.finance._zone(company_id)
        this_start = today.replace(day=1)
        last_end = this_start - timedelta(days=1)
        last_start = last_end.replace(day=1)

        def numbers(start: date, end: date) -> PerformanceNumbers:
            rows = self.repository.deliveries_by_person(
                company_id, tz, start, end, user_id=context.user_id
            )
            sent_back = self.repository.revisions_by_person(
                company_id, tz, start, end, user_id=context.user_id
            )
            return performance(rows[0] if rows else None, sent_back.get(context.user_id, 0))

        return MyPerformanceResponse(
            this_month=numbers(this_start, today), last_month=numbers(last_start, last_end)
        )


dashboard_insights_service = DashboardInsightsService()
