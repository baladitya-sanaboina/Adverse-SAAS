"""Database access for budgets, payments, salaries, payouts and money reports.

Task timestamps are stored in UTC; date filters convert them to the company timezone so that
"today" and "this month" match the owner's calendar.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation

from app.database.connectivity import database_pool
from app.repositories.package_repository import package_charges_sql
from app.schemas.production import PaymentListFilters

_BILLABLE = "('APPROVED','COMPLETED')"
_CLOSED = "('APPROVED','COMPLETED','CANCELLED')"


def _one(cursor: Any) -> tuple[Any, ...]:
    """Fetch the single row an aggregate query always returns."""
    row = cursor.fetchone()
    if row is None:
        raise RuntimeError("Expected one row from an aggregate query.")
    return tuple(row)


def _local_date(column: str) -> str:
    """SQL expression for a UTC timestamp column as a date in the company timezone."""
    return f"(({column}) AT TIME ZONE 'UTC' AT TIME ZONE %(tz)s)::date"


def _range_sql(expression: str, start: date | None, end: date | None) -> str:
    parts = []
    if start is not None:
        parts.append(f"{expression} >= %(start)s")
    if end is not None:
        parts.append(f"{expression} <= %(end)s")
    return " AND ".join(parts) if parts else "TRUE"


@dataclass(frozen=True)
class BudgetEntryRow:
    id: UUID
    type: str
    amount: Decimal
    currency: str
    note: str
    created_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class ClientPaymentRow:
    id: UUID
    client_id: UUID
    client_name: str
    client_code: str
    amount: Decimal
    currency: str
    received_on: date
    method: str
    reference: str
    note: str
    created_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class SalaryRecordRow:
    id: UUID
    user_id: UUID
    monthly_amount: Decimal
    currency: str
    effective_from: date
    effective_to: date | None
    note: str
    created_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class SalaryPaymentRow:
    id: UUID
    user_id: UUID
    employee_name: str
    period_month: date
    amount: Decimal
    currency: str
    paid_on: date
    method: str
    reference: str
    note: str
    created_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class PayoutRow:
    id: UUID
    manager_user_id: UUID
    manager_name: str
    amount: Decimal
    currency: str
    paid_on: date
    method: str
    reference: str
    note: str
    created_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class CommissionTaskRow:
    task_id: UUID
    number: int
    title: str
    service_name: str
    status: str
    commission: Decimal
    approved_at: datetime | None


@dataclass(frozen=True)
class TeamWorkRow:
    task_id: UUID
    number: int
    day: date
    title: str
    client_name: str
    service_name: str
    person_id: UUID | None
    person_name: str
    person_role: str | None  # ADMIN, MANAGER, EMPLOYEE; None when nobody was assigned
    value: Decimal
    commission: Decimal


@dataclass(frozen=True)
class EarningRow:
    """One piece of delivered work for the Admin's earnings (2026-11-28): what the client is
    charged and the manager's commission on it. A monthly package charge has no commission."""

    key: str
    day: date
    title: str
    client_name: str
    service_name: str
    amount: Decimal
    commission: Decimal


@dataclass(frozen=True)
class DeliveryRow:
    """A delivered (approved/completed) task as a client may see it: no code, people or costs."""

    task_id: UUID | None  # None for a monthly package charge
    title: str
    service_name: str
    delivered_on: date
    amount: Decimal
    kind: str = "WORK"  # WORK (a video) or PACKAGE (a monthly package charge)
    delivered_at: datetime | None = None  # when it was approved (UTC), for sheet order


@dataclass(frozen=True)
class ServiceCountRow:
    service_id: UUID
    service_name: str
    service_code: str
    completed: int
    in_progress: int
    charged: Decimal
    commission: Decimal


@dataclass(frozen=True)
class ClientBalanceRow:
    client_id: UUID
    client_name: str
    client_code: str
    total_tasks: int
    completed_tasks: int
    open_tasks: int
    billed_in_range: Decimal
    received_in_range: Decimal
    billed_all_time: Decimal
    received_all_time: Decimal
    budget_total: Decimal
    last_payment_on: date | None = None
    unpaid_invoices: int = 0
    overdue_invoices: int = 0


@dataclass(frozen=True)
class PersonWorkRow:
    user_id: UUID
    name: str
    role: str
    total_tasks: int
    completed_tasks: int
    open_tasks: int
    commission_in_range: Decimal
    commission_all_time: Decimal
    payouts_in_range: Decimal
    payouts_all_time: Decimal
    salary_paid_in_range: Decimal
    salary_paid_all_time: Decimal


@dataclass(frozen=True)
class TaskCountsRow:
    open_tasks: int
    unassigned: int
    in_review: int
    overdue: int


@dataclass(frozen=True)
class AttentionTaskRow:
    id: UUID
    number: int
    title: str
    client_name: str
    assignee_name: str | None
    due_date: date
    status: str


class SalaryDateConflict(Exception):
    pass


class FinanceRepository:
    # -- company settings ----------------------------------------------------------------

    def payslip_person(self, company_id: UUID, user_id: UUID) -> dict[str, str] | None:
        """The employee details printed on a payslip."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT u.name, COALESCE(NULLIF(u.recovery_email, ''), u.email), "
                "COALESCE(e.employee_code, ''), COALESCE(e.designation, ''), "
                "COALESCE(d.name, ''), e.joining_date "
                "FROM users u LEFT JOIN employees e ON e.user_id = u.id "
                "LEFT JOIN departments d ON d.id = e.department_id "
                "WHERE u.id = %s AND u.company_id = %s",
                (user_id, company_id),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {
            "name": str(row[0]),
            "email": str(row[1] or ""),
            "code": str(row[2]),
            "designation": str(row[3]),
            "department": str(row[4]),
            "joining_date": f"{row[5]:%d %b %Y}" if row[5] else "",
        }

    def company_timezone(self, company_id: UUID) -> str:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT COALESCE(NULLIF(d.timezone,''), NULLIF(c.timezone,''), 'UTC') "
                "FROM companies c LEFT JOIN company_tenant_defaults d ON d.company_id=c.id "
                "WHERE c.id=%s",
                (company_id,),
            )
            row = cursor.fetchone()
            return str(row[0]) if row else "UTC"

    def company_currency(self, company_id: UUID) -> str:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            return self._currency(cursor, company_id)

    @staticmethod
    def _currency(cursor: Any, company_id: UUID) -> str:
        cursor.execute(
            "SELECT COALESCE(NULLIF(currency,''),'INR') FROM company_tenant_defaults "
            "WHERE company_id=%s",
            (company_id,),
        )
        row = cursor.fetchone()
        return str(row[0]).upper() if row and row[0] else "INR"

    @staticmethod
    def _audit(
        cursor: Any, actor_id: UUID, company_id: UUID, action: str, details: dict[str, str]
    ) -> None:
        from psycopg.types.json import Jsonb

        cursor.execute(
            "INSERT INTO company_setting_audits(id,actor_id,company_id,action,details,created_at)"
            " VALUES(%s,%s,%s,%s,%s,NOW())",
            (uuid4(), actor_id, company_id, action, Jsonb(details)),
        )

    # -- client budgets ------------------------------------------------------------------

    def list_budget_entries(self, company_id: UUID, client_id: UUID) -> list[BudgetEntryRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT b.id,b.type::text,b.amount,b.currency,b.note,u.name,b.created_at "
                "FROM client_budget_entries b JOIN users u ON u.id=b.created_by_id "
                "WHERE b.company_id=%s AND b.client_id=%s ORDER BY b.created_at DESC",
                (company_id, client_id),
            )
            return [BudgetEntryRow(*row) for row in cursor.fetchall()]

    def add_budget_entry(
        self,
        company_id: UUID,
        client_id: UUID,
        actor_id: UUID,
        entry_type: str,
        amount: Decimal,
        note: str,
    ) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            currency = self._currency(cursor, company_id)
            cursor.execute(
                "INSERT INTO client_budget_entries(id,company_id,client_id,type,amount,currency,"
                'note,created_by_id,created_at) VALUES(%s,%s,%s,%s::"ClientBudgetEntryType",'
                "%s,%s,%s,%s,NOW())",
                (uuid4(), company_id, client_id, entry_type, amount, currency, note, actor_id),
            )
            self._audit(
                cursor,
                actor_id,
                company_id,
                "CLIENT_BUDGET_ENTRY_ADDED",
                {"client_id": str(client_id), "type": entry_type, "amount": str(amount)},
            )

    # -- client payments -----------------------------------------------------------------

    _CLIENT_PAYMENT_SELECT = """
        SELECT p.id,p.client_id,c.name,c.code,p.amount,p.currency,p.received_on,p.method::text,
            p.reference,p.note,u.name,p.created_at
        FROM client_payments p
        JOIN clients c ON c.id=p.client_id
        JOIN users u ON u.id=p.created_by_id
    """

    def list_client_payments(
        self, company_id: UUID, filters: PaymentListFilters
    ) -> tuple[list[ClientPaymentRow], int, Decimal]:
        where, params = self._payment_where("p", "client_id", "received_on", company_id, filters)
        return self._paged(
            self._CLIENT_PAYMENT_SELECT,
            "FROM client_payments p",
            where,
            params,
            "p.received_on DESC, p.created_at DESC",
            filters,
            ClientPaymentRow,
        )

    def list_client_payments_for_client(
        self, company_id: UUID, client_id: UUID
    ) -> list[ClientPaymentRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._CLIENT_PAYMENT_SELECT
                + "WHERE p.company_id=%s AND p.client_id=%s ORDER BY p.received_on DESC",
                (company_id, client_id),
            )
            return [ClientPaymentRow(*row) for row in cursor.fetchall()]

    def get_client_payment(self, company_id: UUID, payment_id: UUID) -> ClientPaymentRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._CLIENT_PAYMENT_SELECT + "WHERE p.company_id=%s AND p.id=%s",
                (company_id, payment_id),
            )
            row = cursor.fetchone()
            return ClientPaymentRow(*row) if row else None

    def create_client_payment(
        self, company_id: UUID, actor_id: UUID, values: dict[str, Any]
    ) -> UUID:
        payment_id = uuid4()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            currency = self._currency(cursor, company_id)
            cursor.execute(
                "INSERT INTO client_payments(id,company_id,client_id,amount,currency,received_on,"
                "method,reference,note,created_by_id,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,"
                '%s,%s::"PaymentMethod",%s,%s,%s,NOW(),NOW())',
                (
                    payment_id,
                    company_id,
                    values["client_id"],
                    values["amount"],
                    currency,
                    values["received_on"],
                    values["method"],
                    values["reference"],
                    values["note"],
                    actor_id,
                ),
            )
            self._audit(
                cursor,
                actor_id,
                company_id,
                "CLIENT_PAYMENT_RECORDED",
                {"payment_id": str(payment_id), "amount": str(values["amount"])},
            )
        return payment_id

    def delete_payment(
        self, table: str, company_id: UUID, payment_id: UUID, actor_id: UUID
    ) -> bool:
        if table not in {"client_payments", "salary_payments", "manager_payouts"}:
            raise ValueError("Unknown payment table.")
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"DELETE FROM {table} WHERE company_id=%s AND id=%s RETURNING amount",
                (company_id, payment_id),
            )
            row = cursor.fetchone()
            if row is None:
                return False
            self._audit(
                cursor,
                actor_id,
                company_id,
                f"{table.upper()}_DELETED",
                {"payment_id": str(payment_id), "amount": str(row[0])},
            )
            return True

    _EDITABLE_PAYMENT_COLUMNS = {
        "client_payments": {"client_id", "amount", "received_on", "method", "reference", "note"},
        "salary_payments": {"period_month", "amount", "paid_on", "method", "reference", "note"},
        "manager_payouts": {"amount", "paid_on", "method", "reference", "note"},
    }

    def update_payment(
        self,
        table: str,
        company_id: UUID,
        payment_id: UUID,
        actor_id: UUID,
        updates: dict[str, Any],
    ) -> bool:
        """Edit a recorded payment. Only whitelisted columns of the given table can change."""
        allowed = self._EDITABLE_PAYMENT_COLUMNS.get(table)
        if allowed is None:
            raise ValueError("Unknown payment table.")
        unknown = set(updates) - allowed
        if unknown:
            raise ValueError(f"Columns not allowed: {sorted(unknown)}")
        if not updates:
            return True
        assignments = ", ".join(
            f'{column} = %({column})s{"::\"PaymentMethod\"" if column == "method" else ""}'
            for column in updates
        )
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {table} SET {assignments}, updated_at = NOW() "
                "WHERE company_id = %(company)s AND id = %(id)s RETURNING id",
                {**updates, "company": company_id, "id": payment_id},
            )
            if cursor.fetchone() is None:
                return False
            self._audit(
                cursor,
                actor_id,
                company_id,
                f"{table.upper()}_UPDATED",
                {
                    "payment_id": str(payment_id),
                    **{key: str(value) for key, value in updates.items()},
                },
            )
            return True

    # -- salaries ------------------------------------------------------------------------

    def update_salary_record(
        self,
        company_id: UUID,
        record_id: UUID,
        actor_id: UUID,
        monthly_amount: Decimal | None,
        note: str | None,
    ) -> UUID | None:
        """Correct a salary rate's amount or note. Returns the employee's user id."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE employee_salaries SET monthly_amount = COALESCE(%s, monthly_amount), "
                "note = COALESCE(%s, note) WHERE company_id = %s AND id = %s RETURNING user_id",
                (monthly_amount, note, company_id, record_id),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            self._audit(
                cursor,
                actor_id,
                company_id,
                "EMPLOYEE_SALARY_UPDATED",
                {"record_id": str(record_id), "monthly_amount": str(monthly_amount)},
            )
            return UUID(str(row[0]))

    def delete_salary_record(
        self, company_id: UUID, record_id: UUID, actor_id: UUID
    ) -> UUID | None:
        """Remove a salary rate and close the gap: the previous rate runs until the next one."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT user_id FROM employee_salaries WHERE company_id = %s AND id = %s",
                (company_id, record_id),
            )
            owner = cursor.fetchone()
            if owner is None:
                return None
            user_id = UUID(str(owner[0]))
            cursor.execute(
                "SELECT id, effective_from, effective_to FROM employee_salaries "
                "WHERE company_id = %s AND user_id = %s ORDER BY effective_from FOR UPDATE",
                (company_id, user_id),
            )
            rows = cursor.fetchall()
            index = next(i for i, row in enumerate(rows) if row[0] == record_id)
            deleted = rows[index]
            cursor.execute("DELETE FROM employee_salaries WHERE id = %s", (record_id,))
            if index > 0 and rows[index - 1][2] == deleted[1]:
                cursor.execute(
                    "UPDATE employee_salaries SET effective_to = %s WHERE id = %s",
                    (deleted[2], rows[index - 1][0]),
                )
            self._audit(
                cursor,
                actor_id,
                company_id,
                "EMPLOYEE_SALARY_DELETED",
                {"record_id": str(record_id), "user_id": str(user_id)},
            )
            return user_id

    def list_salary_records(self, company_id: UUID, user_id: UUID | None) -> list[SalaryRecordRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT s.id,s.user_id,s.monthly_amount,s.currency,s.effective_from,s.effective_to,"
                "s.note,u.name,s.created_at FROM employee_salaries s "
                "JOIN users u ON u.id=s.created_by_id "
                "WHERE s.company_id=%(company)s AND (%(user)s::uuid IS NULL OR s.user_id=%(user)s::uuid) "
                "ORDER BY s.user_id, s.effective_from DESC",
                {"company": company_id, "user": user_id},
            )
            return [SalaryRecordRow(*row) for row in cursor.fetchall()]

    def set_salary(
        self,
        company_id: UUID,
        actor_id: UUID,
        user_id: UUID,
        monthly_amount: Decimal,
        effective_from: date,
        note: str,
    ) -> None:
        """Add a salary from ``effective_from`` while keeping earlier salaries as history.

        A salary on the same start date is corrected in place.
        """
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id,effective_from,effective_to FROM employee_salaries "
                "WHERE company_id=%s AND user_id=%s ORDER BY effective_from FOR UPDATE",
                (company_id, user_id),
            )
            rows = cursor.fetchall()
            same_day = next((row for row in rows if row[1] == effective_from), None)
            if same_day is not None:
                cursor.execute(
                    "UPDATE employee_salaries SET monthly_amount=%s, note=%s WHERE id=%s",
                    (monthly_amount, note, same_day[0]),
                )
            else:
                previous = [row for row in rows if row[1] < effective_from]
                following = [row for row in rows if row[1] > effective_from]
                if previous:
                    last = previous[-1]
                    if last[2] is None or last[2] > effective_from:
                        cursor.execute(
                            "UPDATE employee_salaries SET effective_to=%s WHERE id=%s",
                            (effective_from, last[0]),
                        )
                effective_to = following[0][1] if following else None
                currency = self._currency(cursor, company_id)
                try:
                    cursor.execute(
                        "INSERT INTO employee_salaries(id,company_id,user_id,monthly_amount,"
                        "currency,effective_from,effective_to,note,created_by_id,created_at) "
                        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())",
                        (
                            uuid4(),
                            company_id,
                            user_id,
                            monthly_amount,
                            currency,
                            effective_from,
                            effective_to,
                            note,
                            actor_id,
                        ),
                    )
                except UniqueViolation as error:
                    raise SalaryDateConflict() from error
            self._audit(
                cursor,
                actor_id,
                company_id,
                "EMPLOYEE_SALARY_SET",
                {
                    "user_id": str(user_id),
                    "monthly_amount": str(monthly_amount),
                    "effective_from": effective_from.isoformat(),
                },
            )

    _SALARY_PAYMENT_SELECT = """
        SELECT p.id,p.user_id,e.name,p.period_month,p.amount,p.currency,p.paid_on,p.method::text,
            p.reference,p.note,u.name,p.created_at
        FROM salary_payments p
        JOIN users e ON e.id=p.user_id
        JOIN users u ON u.id=p.created_by_id
    """

    def list_salary_payments(
        self, company_id: UUID, filters: PaymentListFilters
    ) -> tuple[list[SalaryPaymentRow], int, Decimal]:
        where, params = self._payment_where("p", "user_id", "paid_on", company_id, filters)
        return self._paged(
            self._SALARY_PAYMENT_SELECT,
            "FROM salary_payments p",
            where,
            params,
            "p.paid_on DESC, p.created_at DESC",
            filters,
            SalaryPaymentRow,
        )

    def list_salary_payments_for(self, company_id: UUID, user_id: UUID) -> list[SalaryPaymentRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._SALARY_PAYMENT_SELECT
                + "WHERE p.company_id=%s AND p.user_id=%s ORDER BY p.period_month DESC, p.paid_on DESC",
                (company_id, user_id),
            )
            return [SalaryPaymentRow(*row) for row in cursor.fetchall()]

    def get_salary_payment(self, company_id: UUID, payment_id: UUID) -> SalaryPaymentRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._SALARY_PAYMENT_SELECT + "WHERE p.company_id=%s AND p.id=%s",
                (company_id, payment_id),
            )
            row = cursor.fetchone()
            return SalaryPaymentRow(*row) if row else None

    def create_salary_payment(
        self, company_id: UUID, actor_id: UUID, values: dict[str, Any]
    ) -> UUID:
        payment_id = uuid4()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            currency = self._currency(cursor, company_id)
            cursor.execute(
                "INSERT INTO salary_payments(id,company_id,user_id,period_month,amount,currency,"
                "paid_on,method,reference,note,created_by_id,created_at,updated_at) VALUES(%s,%s,"
                '%s,%s,%s,%s,%s,%s::"PaymentMethod",%s,%s,%s,NOW(),NOW())',
                (
                    payment_id,
                    company_id,
                    values["user_id"],
                    values["period_month"],
                    values["amount"],
                    currency,
                    values["paid_on"],
                    values["method"],
                    values["reference"],
                    values["note"],
                    actor_id,
                ),
            )
            self._audit(
                cursor,
                actor_id,
                company_id,
                "SALARY_PAYMENT_RECORDED",
                {"payment_id": str(payment_id), "amount": str(values["amount"])},
            )
        return payment_id

    def salary_paid_by_month(self, company_id: UUID, user_id: UUID) -> dict[date, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT period_month, SUM(amount) FROM salary_payments "
                "WHERE company_id=%s AND user_id=%s GROUP BY period_month",
                (company_id, user_id),
            )
            return {row[0]: Decimal(row[1]) for row in cursor.fetchall()}

    def salary_paid_totals(self, company_id: UUID) -> dict[UUID, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, SUM(amount) FROM salary_payments WHERE company_id=%s "
                "GROUP BY user_id",
                (company_id,),
            )
            return {row[0]: Decimal(row[1]) for row in cursor.fetchall()}

    # -- manager payouts -----------------------------------------------------------------

    _PAYOUT_SELECT = """
        SELECT p.id,p.manager_user_id,m.name,p.amount,p.currency,p.paid_on,p.method::text,
            p.reference,p.note,u.name,p.created_at
        FROM manager_payouts p
        JOIN users m ON m.id=p.manager_user_id
        JOIN users u ON u.id=p.created_by_id
    """

    def list_payouts(
        self, company_id: UUID, filters: PaymentListFilters
    ) -> tuple[list[PayoutRow], int, Decimal]:
        where, params = self._payment_where("p", "manager_user_id", "paid_on", company_id, filters)
        return self._paged(
            self._PAYOUT_SELECT,
            "FROM manager_payouts p",
            where,
            params,
            "p.paid_on DESC, p.created_at DESC",
            filters,
            PayoutRow,
        )

    def list_payouts_for(self, company_id: UUID, manager_id: UUID) -> list[PayoutRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._PAYOUT_SELECT
                + "WHERE p.company_id=%s AND p.manager_user_id=%s ORDER BY p.paid_on DESC",
                (company_id, manager_id),
            )
            return [PayoutRow(*row) for row in cursor.fetchall()]

    def get_payout(self, company_id: UUID, payout_id: UUID) -> PayoutRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._PAYOUT_SELECT + "WHERE p.company_id=%s AND p.id=%s",
                (company_id, payout_id),
            )
            row = cursor.fetchone()
            return PayoutRow(*row) if row else None

    def create_payout(self, company_id: UUID, actor_id: UUID, values: dict[str, Any]) -> UUID:
        payout_id = uuid4()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            currency = self._currency(cursor, company_id)
            cursor.execute(
                "INSERT INTO manager_payouts(id,company_id,manager_user_id,amount,currency,paid_on,"
                "method,reference,note,created_by_id,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,"
                '%s,%s::"PaymentMethod",%s,%s,%s,NOW(),NOW())',
                (
                    payout_id,
                    company_id,
                    values["manager_user_id"],
                    values["amount"],
                    currency,
                    values["paid_on"],
                    values["method"],
                    values["reference"],
                    values["note"],
                    actor_id,
                ),
            )
            self._audit(
                cursor,
                actor_id,
                company_id,
                "MANAGER_PAYOUT_RECORDED",
                {"payout_id": str(payout_id), "amount": str(values["amount"])},
            )
        return payout_id

    # -- earnings ------------------------------------------------------------------------

    def manager_commission_tasks(
        self, company_id: UUID, manager_id: UUID
    ) -> list[CommissionTaskRow]:
        """Every non-cancelled task assigned to this manager, with its commission."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT t.id, t.number, t.title, s.name, t.status::text,
                    COALESCE(t.commission_final, 0), t.approved_at
                FROM tasks t JOIN company_services s ON s.id=t.service_id
                WHERE t.company_id=%s AND t.assignee_user_id=%s
                  AND t.assignee_type='MANAGER' AND t.status <> 'CANCELLED'
                ORDER BY t.approved_at DESC NULLS FIRST, t.created_at DESC
                """,
                (company_id, manager_id),
            )
            return [CommissionTaskRow(*row) for row in cursor.fetchall()]

    def manager_commission_in_range(
        self, company_id: UUID, manager_id: UUID, tz: str, start: date, end: date
    ) -> Decimal:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COALESCE(SUM(commission_final),0) FROM tasks
                WHERE company_id=%(company)s AND assignee_user_id=%(manager)s
                  AND assignee_type='MANAGER' AND status IN {_BILLABLE}
                  AND {_range_sql(_local_date("approved_at"), start, end)}
                """,
                {
                    "company": company_id,
                    "manager": manager_id,
                    "tz": tz,
                    "start": start,
                    "end": end,
                },
            )
            return Decimal(_one(cursor)[0])

    def manager_payout_totals(self, company_id: UUID) -> dict[UUID, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT manager_user_id, SUM(amount) FROM manager_payouts WHERE company_id=%s "
                "GROUP BY manager_user_id",
                (company_id,),
            )
            return {row[0]: Decimal(row[1]) for row in cursor.fetchall()}

    def manager_earned_totals(self, company_id: UUID) -> dict[UUID, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT assignee_user_id, SUM(commission_final) FROM tasks WHERE company_id=%s "
                f"AND assignee_type='MANAGER' AND status IN {_BILLABLE} GROUP BY assignee_user_id",
                (company_id,),
            )
            return {row[0]: Decimal(row[1]) for row in cursor.fetchall()}

    # -- client summaries ----------------------------------------------------------------

    def client_service_counts(
        self,
        company_id: UUID,
        client_id: UUID | None,
        tz: str,
        start: date | None,
        end: date | None,
    ) -> list[ServiceCountRow]:
        """Per-service counts and money. Completed/charged use the approval date range;
        in-progress counts open work regardless of date."""
        approved_in_range = _range_sql(_local_date("t.approved_at"), start, end)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT s.id, s.name, s.code,
                  COUNT(t.id) FILTER (WHERE t.status IN {_BILLABLE} AND {approved_in_range}),
                  COUNT(t.id) FILTER (WHERE t.status NOT IN {_CLOSED}),
                  COALESCE(SUM(t.client_price_final) FILTER (
                    WHERE t.status IN {_BILLABLE} AND {approved_in_range}), 0),
                  COALESCE(SUM(t.commission_final) FILTER (
                    WHERE t.status IN {_BILLABLE} AND {approved_in_range}), 0)
                FROM company_services s
                LEFT JOIN tasks t ON t.service_id = s.id AND t.company_id = s.company_id
                  AND (%(client)s::uuid IS NULL OR t.client_id = %(client)s::uuid)
                WHERE s.company_id = %(company)s
                GROUP BY s.id, s.name, s.code, s.sort_order
                HAVING COUNT(t.id) > 0 OR BOOL_OR(s.status = 'ACTIVE')
                ORDER BY s.sort_order, s.name
                """,
                {"company": company_id, "client": client_id, "tz": tz, "start": start, "end": end},
            )
            return [
                ServiceCountRow(
                    row[0],
                    row[1],
                    row[2],
                    int(row[3]),
                    int(row[4]),
                    Decimal(row[5]),
                    Decimal(row[6]),
                )
                for row in cursor.fetchall()
            ]

    def client_balances(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[ClientBalanceRow]:
        """Per-client work and money: counts/billing in range plus all-time balance."""
        created_in_range = _range_sql(_local_date("t.created_at"), start, end)
        approved_in_range = _range_sql(_local_date("t.approved_at"), start, end)
        received_in_range = _range_sql("p.received_on", start, end)
        charged_in_range = _range_sql("pk.charge_on", start, end)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT c.id, c.name, c.code,
                  COALESCE(work.total, 0), COALESCE(work.completed, 0), COALESCE(work.open, 0),
                  COALESCE(work.billed_range, 0) + COALESCE(packages.billed_range, 0),
                  COALESCE(paid.received_range, 0),
                  COALESCE(work.billed_all, 0) + COALESCE(packages.billed_all, 0),
                  COALESCE(paid.received_all, 0),
                  COALESCE(budget.total, 0),
                  paid.last_on, COALESCE(bills.unpaid, 0), COALESCE(bills.overdue, 0)
                FROM clients c
                LEFT JOIN LATERAL (
                  SELECT
                    COUNT(*) FILTER (WHERE {created_in_range}) AS total,
                    COUNT(*) FILTER (WHERE t.status IN {_BILLABLE} AND {approved_in_range})
                      AS completed,
                    COUNT(*) FILTER (WHERE t.status NOT IN {_CLOSED}) AS open,
                    SUM(t.client_price_final) FILTER (
                      WHERE t.status IN {_BILLABLE} AND {approved_in_range}) AS billed_range,
                    SUM(t.client_price_final) FILTER (WHERE t.status IN {_BILLABLE}) AS billed_all
                  FROM tasks t WHERE t.client_id = c.id
                ) work ON TRUE
                LEFT JOIN LATERAL (
                  SELECT SUM(pk.amount) FILTER (WHERE {charged_in_range}) AS billed_range,
                    SUM(pk.amount) AS billed_all
                  FROM {package_charges_sql()} pk WHERE pk.client_id = c.id
                ) packages ON TRUE
                LEFT JOIN LATERAL (
                  SELECT SUM(p.amount) FILTER (WHERE {received_in_range}) AS received_range,
                    SUM(p.amount) AS received_all, MAX(p.received_on) AS last_on
                  FROM client_payments p WHERE p.client_id = c.id
                ) paid ON TRUE
                LEFT JOIN LATERAL (
                  SELECT COUNT(*) AS unpaid,
                    COUNT(*) FILTER (
                      WHERE i.due_date < (now() AT TIME ZONE %(tz)s)::date) AS overdue
                  FROM invoices i WHERE i.client_id = c.id AND i.status = 'SENT'
                ) bills ON TRUE
                LEFT JOIN LATERAL (
                  SELECT SUM(b.amount) AS total FROM client_budget_entries b
                  WHERE b.client_id = c.id
                ) budget ON TRUE
                WHERE c.company_id = %(company)s
                ORDER BY c.name
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [
                ClientBalanceRow(
                    row[0],
                    row[1],
                    row[2],
                    int(row[3]),
                    int(row[4]),
                    int(row[5]),
                    Decimal(row[6]),
                    Decimal(row[7]),
                    Decimal(row[8]),
                    Decimal(row[9]),
                    Decimal(row[10]),
                    row[11],
                    int(row[12]),
                    int(row[13]),
                )
                for row in cursor.fetchall()
            ]

    def client_deliveries(
        self,
        company_id: UUID,
        client_id: UUID,
        tz: str,
        start: date | None = None,
        end: date | None = None,
        limit: int | None = None,
    ) -> list[DeliveryRow]:
        """Delivered (billable) work of one client, newest first, dated in the company timezone."""
        delivered = _local_date("t.approved_at")
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT x.id, x.title, x.service, x.day, x.amount, x.kind, x.sort_at FROM (
                  SELECT t.id, t.title, s.name AS service, {delivered} AS day,
                    t.client_price_final AS amount, 'WORK' AS kind, t.approved_at AS sort_at
                  FROM tasks t JOIN company_services s ON s.id = t.service_id
                  WHERE t.company_id=%(company)s AND t.client_id=%(client)s
                    AND t.status IN {_BILLABLE}
                    AND t.approved_at IS NOT NULL AND {_range_sql(delivered, start, end)}
                  UNION ALL
                  SELECT NULL::uuid, pk.name || ' · ' || to_char(pk.charge_on, 'Mon YYYY'),
                    'Monthly package', pk.charge_on, pk.amount, 'PACKAGE',
                    pk.charge_on::timestamp
                  FROM {package_charges_sql()} pk
                  WHERE pk.client_id = %(client)s AND {_range_sql("pk.charge_on", start, end)}
                ) x
                ORDER BY x.day DESC, x.sort_at DESC, x.id
                {"LIMIT %(limit)s" if limit else ""}
                """,
                {
                    "company": company_id,
                    "client": client_id,
                    "tz": tz,
                    "start": start,
                    "end": end,
                    "limit": limit,
                },
            )
            return [DeliveryRow(*row) for row in cursor.fetchall()]

    def client_month_charged(
        self, company_id: UUID, client_id: UUID, tz: str, start: date, end: date
    ) -> Decimal:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                  (SELECT COALESCE(SUM(client_price_final),0) FROM tasks
                   WHERE company_id=%(company)s AND client_id=%(client)s AND status IN {_BILLABLE}
                     AND {_range_sql(_local_date("approved_at"), start, end)})
                  + (SELECT COALESCE(SUM(pk.amount),0) FROM {package_charges_sql()} pk
                     WHERE pk.client_id=%(client)s AND {_range_sql("pk.charge_on", start, end)})
                """,
                {"company": company_id, "client": client_id, "tz": tz, "start": start, "end": end},
            )
            return Decimal(_one(cursor)[0])

    # -- team and company summaries ------------------------------------------------------

    def people_work(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[PersonWorkRow]:
        created_in_range = _range_sql(_local_date("t.created_at"), start, end)
        approved_in_range = _range_sql(_local_date("t.approved_at"), start, end)
        paid_in_range = _range_sql("p.paid_on", start, end)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT u.id, u.name,
                  CASE r.code WHEN 'COMPANY_MANAGER' THEN 'MANAGER' ELSE 'EMPLOYEE' END,
                  COALESCE(work.total, 0), COALESCE(work.completed, 0), COALESCE(work.open, 0),
                  COALESCE(work.commission_range, 0), COALESCE(work.commission_all, 0),
                  COALESCE(payout.in_range, 0), COALESCE(payout.all_time, 0),
                  COALESCE(salary.in_range, 0), COALESCE(salary.all_time, 0)
                FROM users u
                JOIN roles r ON r.id = u.role_id
                LEFT JOIN LATERAL (
                  SELECT
                    COUNT(*) FILTER (WHERE t.status <> 'CANCELLED' AND {created_in_range})
                      AS total,
                    COUNT(*) FILTER (WHERE t.status IN {_BILLABLE} AND {approved_in_range})
                      AS completed,
                    COUNT(*) FILTER (WHERE t.status NOT IN {_CLOSED}) AS open,
                    SUM(t.commission_final) FILTER (
                      WHERE t.status IN {_BILLABLE} AND {approved_in_range}) AS commission_range,
                    SUM(t.commission_final) FILTER (WHERE t.status IN {_BILLABLE})
                      AS commission_all
                  FROM tasks t WHERE t.assignee_user_id = u.id AND t.company_id = u.company_id
                ) work ON TRUE
                LEFT JOIN LATERAL (
                  SELECT SUM(p.amount) FILTER (WHERE {paid_in_range}) AS in_range,
                    SUM(p.amount) AS all_time
                  FROM manager_payouts p WHERE p.manager_user_id = u.id
                ) payout ON TRUE
                LEFT JOIN LATERAL (
                  SELECT SUM(p.amount) FILTER (WHERE {paid_in_range}) AS in_range,
                    SUM(p.amount) AS all_time
                  FROM salary_payments p WHERE p.user_id = u.id
                ) salary ON TRUE
                WHERE u.company_id = %(company)s
                  AND r.code IN ('COMPANY_MANAGER', 'COMPANY_EMPLOYEE')
                  -- A removed person keeps their history but leaves the lists (2026-11-28).
                  AND u.status <> 'INACTIVE'
                ORDER BY u.name
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [
                PersonWorkRow(
                    row[0],
                    row[1],
                    row[2],
                    int(row[3]),
                    int(row[4]),
                    int(row[5]),
                    Decimal(row[6]),
                    Decimal(row[7]),
                    Decimal(row[8]),
                    Decimal(row[9]),
                    Decimal(row[10]),
                    Decimal(row[11]),
                )
                for row in cursor.fetchall()
            ]

    def delivered_work(self, company_id: UUID, tz: str, start: date | None) -> list[EarningRow]:
        """Every billable delivery since `start` (all clients), newest first, dated in the
        company timezone: approved work and monthly package charges."""
        delivered = _local_date("t.approved_at")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT x.key, x.day, x.title, x.client, x.service, x.amount, x.commission FROM (
                  SELECT t.id::text AS key, {delivered} AS day, t.title, c.name AS client,
                    s.name AS service, COALESCE(t.client_price_final, 0) AS amount,
                    COALESCE(t.commission_final, 0) AS commission, t.approved_at AS sort_at
                  FROM tasks t
                  JOIN clients c ON c.id = t.client_id
                  JOIN company_services s ON s.id = t.service_id
                  WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                    AND t.approved_at IS NOT NULL AND {_range_sql(delivered, start, None)}
                  UNION ALL
                  SELECT 'package-' || pk.package_id::text || '-' || pk.charge_on::text,
                    pk.charge_on, pk.name || ' · ' || to_char(pk.charge_on, 'Mon YYYY'), c.name,
                    'Monthly package', pk.amount, 0, pk.charge_on::timestamp
                  FROM {package_charges_sql()} pk JOIN clients c ON c.id = pk.client_id
                  WHERE {_range_sql("pk.charge_on", start, None)}
                ) x
                ORDER BY x.day DESC, x.sort_at DESC
                """,
                {"company": company_id, "tz": tz, "start": start, "end": None},
            )
            return [EarningRow(*row) for row in cursor.fetchall()]

    def cash_in_range(
        self, company_id: UUID, start: date | None, end: date | None
    ) -> tuple[Decimal, int, Decimal, Decimal]:
        """Money that moved in the range (owner decision 2026-11-28, the dashboard follows cash):
        (received from clients, number of client payments, salaries paid, manager top-ups paid)."""
        received = _range_sql("received_on", start, end)
        paid = _range_sql("paid_on", start, end)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                  (SELECT COALESCE(SUM(amount), 0) FROM client_payments
                     WHERE company_id=%(company)s AND {received}),
                  (SELECT COUNT(*) FROM client_payments
                     WHERE company_id=%(company)s AND {received}),
                  (SELECT COALESCE(SUM(amount), 0) FROM salary_payments
                     WHERE company_id=%(company)s AND {paid}),
                  (SELECT COALESCE(SUM(amount), 0) FROM manager_payouts
                     WHERE company_id=%(company)s AND {paid})
                """,
                {"company": company_id, "start": start, "end": end},
            )
            row = _one(cursor)
            return Decimal(row[0]), int(row[1]), Decimal(row[2]), Decimal(row[3])

    def team_work(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> list[TeamWorkRow]:
        """Every approved piece of work in the range with who did it (owner request
        2026-11-28, the Earnings page): client price and the manager commission on it."""
        delivered = _local_date("t.approved_at")
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT t.id, t.number, {delivered}, t.title, c.name, s.name,
                  t.assignee_user_id, COALESCE(u.name, ''), t.assignee_type::text,
                  COALESCE(t.client_price_final, 0), COALESCE(t.commission_final, 0)
                FROM tasks t
                JOIN clients c ON c.id = t.client_id
                JOIN company_services s ON s.id = t.service_id
                LEFT JOIN users u ON u.id = t.assignee_user_id
                WHERE t.company_id=%(company)s AND t.status IN {_BILLABLE}
                  AND t.approved_at IS NOT NULL AND {_range_sql(delivered, start, end)}
                ORDER BY t.approved_at DESC
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            return [TeamWorkRow(*row) for row in cursor.fetchall()]

    def admin_work_in_range(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> tuple[Decimal, int]:
        """(client price, count) of the work the Admin did and approved in the range (owner
        request 2026-11-28: the Admin's own work as its own card)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COALESCE(SUM(client_price_final), 0), COUNT(*)
                FROM tasks
                WHERE company_id=%(company)s AND assignee_type='ADMIN'
                  AND status IN {_BILLABLE} AND approved_at IS NOT NULL
                  AND {_range_sql(_local_date("approved_at"), start, end)}
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            row = _one(cursor)
            return Decimal(row[0]), int(row[1])

    def revenue_in_range(
        self, company_id: UUID, tz: str, start: date | None, end: date | None
    ) -> tuple[Decimal, Decimal, int]:
        """(revenue, manager commission, approved item count) for tasks approved in range."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COALESCE(SUM(client_price_final),0)
                    + (SELECT COALESCE(SUM(pk.amount),0) FROM {package_charges_sql()} pk
                       WHERE {_range_sql("pk.charge_on", start, end)}),
                  COALESCE(SUM(commission_final),0), COUNT(*)
                FROM tasks
                WHERE company_id=%(company)s AND status IN {_BILLABLE}
                  AND {_range_sql(_local_date("approved_at"), start, end)}
                """,
                {"company": company_id, "tz": tz, "start": start, "end": end},
            )
            row = _one(cursor)
            return Decimal(row[0]), Decimal(row[1]), int(row[2])

    def task_counts(self, company_id: UUID, today: date) -> TaskCountsRow:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                  COUNT(*) FILTER (WHERE status NOT IN {_CLOSED}),
                  COUNT(*) FILTER (WHERE status = 'PENDING'),
                  COUNT(*) FILTER (WHERE status IN ('SUBMITTED','REVIEW')),
                  COUNT(*) FILTER (WHERE status NOT IN {_CLOSED} AND due_date < %s)
                FROM tasks WHERE company_id=%s
                """,
                (today, company_id),
            )
            row = _one(cursor)
            return TaskCountsRow(int(row[0]), int(row[1]), int(row[2]), int(row[3]))

    def worker_task_counts(self, company_id: UUID, user_id: UUID, today: date) -> dict[str, int]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='ASSIGNED'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='IN_PROGRESS'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='SUBMITTED'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='REVIEW'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='APPROVED'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status='COMPLETED'),
                  COUNT(*) FILTER (WHERE assignee_user_id=%(user)s AND status NOT IN {_CLOSED}
                    AND due_date < %(today)s),
                  COUNT(*) FILTER (WHERE monitor_user_id=%(user)s AND status NOT IN {_CLOSED})
                FROM tasks WHERE company_id=%(company)s
                  AND (assignee_user_id=%(user)s OR monitor_user_id=%(user)s)
                """,
                {"company": company_id, "user": user_id, "today": today},
            )
            row = _one(cursor)
            keys = (
                "assigned",
                "in_progress",
                "submitted",
                "in_review",
                "approved",
                "completed",
                "overdue",
                "monitoring",
            )
            return {key: int(value) for key, value in zip(keys, row, strict=True)}

    def status_counts(self, company_id: UUID) -> dict[str, int]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT status::text, COUNT(*) FROM tasks WHERE company_id=%s GROUP BY status",
                (company_id,),
            )
            return {str(row[0]): int(row[1]) for row in cursor.fetchall()}

    def attention_tasks(
        self, company_id: UUID, due_by: date, limit: int = 8
    ) -> list[AttentionTaskRow]:
        """Open tasks that are overdue or due on or before ``due_by``, soonest first."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT t.id, t.number, t.title, c.name, a.name, t.due_date, t.status::text
                FROM tasks t
                JOIN clients c ON c.id = t.client_id
                LEFT JOIN users a ON a.id = t.assignee_user_id
                WHERE t.company_id = %s AND t.status NOT IN {_CLOSED}
                  AND t.due_date IS NOT NULL AND t.due_date <= %s
                ORDER BY t.due_date ASC, t.number ASC
                LIMIT %s
                """,
                (company_id, due_by, limit),
            )
            return [AttentionTaskRow(*row) for row in cursor.fetchall()]

    def top_client_by_open_tasks(self, company_id: UUID) -> tuple[UUID, str, str, int] | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT c.id, c.name, c.code, COUNT(*) FROM tasks t JOIN clients c ON c.id=t.client_id
                WHERE t.company_id=%s AND t.status NOT IN {_CLOSED}
                GROUP BY c.id, c.name, c.code ORDER BY COUNT(*) DESC, c.name LIMIT 1
                """,
                (company_id,),
            )
            row = cursor.fetchone()
            return (row[0], row[1], row[2], int(row[3])) if row else None

    # -- helpers -------------------------------------------------------------------------

    @staticmethod
    def _payment_where(
        alias: str,
        subject_column: str,
        date_column: str,
        company_id: UUID,
        filters: PaymentListFilters,
    ) -> tuple[str, dict[str, Any]]:
        clauses = [f"{alias}.company_id = %(company)s"]
        params: dict[str, Any] = {"company": company_id}
        if filters.subject_id:
            clauses.append(f"{alias}.{subject_column} = %(subject)s")
            params["subject"] = filters.subject_id
        if filters.start:
            clauses.append(f"{alias}.{date_column} >= %(start)s")
            params["start"] = filters.start
        if filters.end:
            clauses.append(f"{alias}.{date_column} <= %(end)s")
            params["end"] = filters.end
        return " AND ".join(clauses), params

    @staticmethod
    def _paged(
        select_sql: str,
        from_sql: str,
        where: str,
        params: dict[str, Any],
        order: str,
        filters: PaymentListFilters,
        row_type: Any,
    ) -> tuple[list[Any], int, Decimal]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*), COALESCE(SUM(p.amount),0) {from_sql} WHERE {where}", params
            )
            count_row = _one(cursor)
            cursor.execute(
                f"{select_sql} WHERE {where} ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s",
                {
                    **params,
                    "limit": filters.page_size,
                    "offset": (filters.page - 1) * filters.page_size,
                },
            )
            return (
                [row_type(*row) for row in cursor.fetchall()],
                int(count_row[0]),
                Decimal(count_row[1]),
            )
