"""Read-only queries behind the money-first dashboards (owner request 2026-12-05).

Everything here only reads, except the monthly target. Dates follow the company timezone like the
rest of the finance reports: task timestamps are UTC and are turned into local dates first.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.database.connectivity import database_pool
from app.repositories.finance_repository import _BILLABLE, _local_date, _range_sql
from app.repositories.package_repository import package_charges_sql

_OPEN_WORK = "('PENDING','ASSIGNED','IN_PROGRESS','SUBMITTED','REVIEW')"


@dataclass(frozen=True)
class SeriesDayRow:
    day: date
    received: Decimal
    delivered: Decimal
    salaries: Decimal
    topups: Decimal


@dataclass(frozen=True)
class WorkByRow:
    """Work delivered in a range, grouped by a client or a service."""

    id: UUID | None
    name: str
    code: str
    items: int
    delivered: Decimal
    commission: Decimal


@dataclass(frozen=True)
class PersonDeliveryRow:
    user_id: UUID
    delivered: int
    with_due: int
    on_time: int
    turnaround_days: float | None


@dataclass(frozen=True)
class StageRow:
    status: str
    avg_hours: float | None
    moves: int


@dataclass(frozen=True)
class BilledItemRow:
    client_id: UUID
    day: date
    amount: Decimal


class DashboardInsightsRepository:
    def money_series(self, company_id: UUID, tz: str, since: date) -> list[SeriesDayRow]:
        """Money per day since `since`: received from clients, work delivered (client price and
        package charges), salaries paid and manager top-ups paid."""
        delivered = _local_date("t.approved_at")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT x.day, SUM(x.r), SUM(x.d), SUM(x.s), SUM(x.p) FROM (
                  SELECT received_on AS day, amount AS r, 0::numeric AS d, 0::numeric AS s,
                    0::numeric AS p
                  FROM client_payments WHERE company_id=%(company)s
                  UNION ALL
                  SELECT {delivered}, 0, COALESCE(t.client_price_final, 0), 0, 0 FROM tasks t
                  WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                    AND t.approved_at IS NOT NULL
                  UNION ALL
                  SELECT pk.charge_on, 0, pk.amount, 0, 0 FROM {package_charges_sql()} pk
                  UNION ALL
                  SELECT paid_on, 0, 0, amount, 0 FROM salary_payments
                  WHERE company_id=%(company)s
                  UNION ALL
                  SELECT paid_on, 0, 0, 0, amount FROM manager_payouts
                  WHERE company_id=%(company)s
                ) x
                WHERE x.day >= %(since)s
                GROUP BY x.day ORDER BY x.day
                """,
                {"company": company_id, "tz": tz, "since": since},
            )
            return [
                SeriesDayRow(
                    row[0], Decimal(row[1]), Decimal(row[2]), Decimal(row[3]), Decimal(row[4])
                )
                for row in cursor.fetchall()
            ]

    def pipeline(self, company_id: UUID) -> tuple[Decimal, int]:
        """(client price, count) of work not delivered yet: money that is on its way."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COALESCE(SUM(client_price_final), 0), COUNT(*) FROM tasks
                WHERE company_id=%s AND status IN {_OPEN_WORK}
                """,
                (company_id,),
            )
            row = cursor.fetchone()
            return (Decimal(row[0]), int(row[1])) if row else (Decimal(0), 0)

    def received_by_client(
        self, company_id: UUID, start: date | None, end: date | None
    ) -> dict[UUID, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT client_id, SUM(amount) FROM client_payments
                WHERE company_id=%(company)s AND {_range_sql("received_on", start, end)}
                GROUP BY client_id
                """,
                {"company": company_id, "start": start, "end": end},
            )
            return {row[0]: Decimal(row[1]) for row in cursor.fetchall()}

    def work_by_client(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[WorkByRow]:
        """Delivered work per client in the range, with the manager commission on it."""
        approved = _range_sql(_local_date("t.approved_at"), start, end)
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT c.id, c.name, c.code, COUNT(x.amount), COALESCE(SUM(x.amount), 0),
                  COALESCE(SUM(x.commission), 0)
                FROM clients c
                JOIN (
                  SELECT t.client_id, COALESCE(t.client_price_final, 0) AS amount,
                    COALESCE(t.commission_final, 0) AS commission
                  FROM tasks t
                  WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                    AND t.approved_at IS NOT NULL AND {approved}
                  UNION ALL
                  SELECT pk.client_id, pk.amount, 0 FROM {package_charges_sql()} pk
                  WHERE {_range_sql("pk.charge_on", start, end)}
                ) x ON x.client_id = c.id
                WHERE c.company_id=%(company)s
                GROUP BY c.id, c.name, c.code
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [
                WorkByRow(
                    row[0], row[1], row[2] or "", int(row[3]), Decimal(row[4]), Decimal(row[5])
                )
                for row in cursor.fetchall()
            ]

    def work_by_service(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[WorkByRow]:
        """Delivered work per service in the range; monthly packages as one row of their own."""
        approved = _range_sql(_local_date("t.approved_at"), start, end)
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT s.id, s.name, COUNT(*), COALESCE(SUM(t.client_price_final), 0),
                  COALESCE(SUM(t.commission_final), 0)
                FROM tasks t JOIN company_services s ON s.id = t.service_id
                WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                  AND t.approved_at IS NOT NULL AND {approved}
                GROUP BY s.id, s.name
                UNION ALL
                SELECT NULL::uuid, 'Monthly packages', COUNT(*), COALESCE(SUM(pk.amount), 0), 0
                FROM {package_charges_sql()} pk
                WHERE {_range_sql("pk.charge_on", start, end)}
                HAVING COUNT(*) > 0
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [
                WorkByRow(row[0], row[1], "", int(row[2]), Decimal(row[3]), Decimal(row[4]))
                for row in cursor.fetchall()
            ]

    def deliveries_by_person(
        self,
        company_id: UUID,
        tz: str,
        start: date | None,
        end: date | None,
        user_id: UUID | None = None,
    ) -> list[PersonDeliveryRow]:
        """Per assignee, work approved in the range: how much, how much was on time (handed in
        on or before the due date) and the days from assignment to approval."""
        approved = _range_sql(_local_date("t.approved_at"), start, end)
        handed_in = _local_date("COALESCE(t.submitted_at, t.approved_at)")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT t.assignee_user_id, COUNT(*),
                  COUNT(*) FILTER (WHERE t.due_date IS NOT NULL),
                  COUNT(*) FILTER (WHERE t.due_date IS NOT NULL AND {handed_in} <= t.due_date),
                  AVG(EXTRACT(EPOCH FROM (
                    t.approved_at - COALESCE(t.assigned_at, t.created_at))) / 86400.0)
                FROM tasks t
                WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                  AND t.approved_at IS NOT NULL AND t.assignee_user_id IS NOT NULL
                  AND {approved}
                  AND (%(user)s::uuid IS NULL OR t.assignee_user_id = %(user)s::uuid)
                GROUP BY t.assignee_user_id
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end, "user": user_id},
            )
            return [
                PersonDeliveryRow(
                    row[0],
                    int(row[1]),
                    int(row[2]),
                    int(row[3]),
                    float(row[4]) if row[4] is not None else None,
                )
                for row in cursor.fetchall()
            ]

    def revisions_by_person(
        self,
        company_id: UUID,
        tz: str,
        start: date | None,
        end: date | None,
        user_id: UUID | None = None,
    ) -> dict[UUID, int]:
        """Times work was sent back (Submitted or Review back to work) by someone other than
        the assignee, per assignee, in the range. An assignee taking back their own
        submission is not a revision."""
        moved = _range_sql(_local_date("h.created_at"), start, end)
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT t.assignee_user_id, COUNT(*)
                FROM task_status_history h JOIN tasks t ON t.id = h.task_id
                WHERE h.company_id=%(company)s
                  AND h.from_status IN ('SUBMITTED','REVIEW')
                  AND h.to_status IN ('ASSIGNED','IN_PROGRESS')
                  AND t.assignee_user_id IS NOT NULL
                  AND h.actor_id <> t.assignee_user_id
                  AND {moved}
                  AND (%(user)s::uuid IS NULL OR t.assignee_user_id = %(user)s::uuid)
                GROUP BY t.assignee_user_id
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end, "user": user_id},
            )
            return {row[0]: int(row[1]) for row in cursor.fetchall()}

    def stage_times(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[StageRow]:
        """Average hours work stayed in each open status, for the moves out of it in the range."""
        left = _local_date("x.left_at")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT x.status, AVG(EXTRACT(EPOCH FROM (x.left_at - x.entered_at)) / 3600.0),
                  COUNT(*)
                FROM (
                  SELECT h.to_status::text AS status, h.created_at AS entered_at,
                    LEAD(h.created_at) OVER (PARTITION BY h.task_id ORDER BY h.created_at)
                      AS left_at
                  FROM task_status_history h WHERE h.company_id=%(company)s
                ) x
                WHERE x.left_at IS NOT NULL AND x.status IN {_OPEN_WORK}
                  AND {_range_sql(left, start, end)}
                GROUP BY x.status
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [
                StageRow(row[0], float(row[1]) if row[1] is not None else None, int(row[2]))
                for row in cursor.fetchall()
            ]

    def billed_items(self, company_id: UUID, tz: str) -> list[BilledItemRow]:
        """Every billed piece of work (delivered tasks and package charges), newest first."""
        delivered = _local_date("t.approved_at")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT x.client_id, x.day, x.amount FROM (
                  SELECT t.client_id, {delivered} AS day,
                    COALESCE(t.client_price_final, 0) AS amount
                  FROM tasks t
                  WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                    AND t.approved_at IS NOT NULL
                  UNION ALL
                  SELECT pk.client_id, pk.charge_on, pk.amount FROM {package_charges_sql()} pk
                ) x
                ORDER BY x.day DESC
                """,
                {"company": company_id, "tz": tz},
            )
            return [BilledItemRow(row[0], row[1], Decimal(row[2])) for row in cursor.fetchall()]

    def monthly_target(self, company_id: UUID) -> Decimal | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT monthly_revenue_target FROM companies WHERE id=%s", (company_id,)
            )
            row = cursor.fetchone()
            return Decimal(row[0]) if row and row[0] is not None else None

    def set_monthly_target(self, company_id: UUID, target: Decimal | None) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE companies SET monthly_revenue_target=%s, updated_at=NOW() WHERE id=%s",
                (target, company_id),
            )
