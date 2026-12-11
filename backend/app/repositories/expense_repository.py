"""Expenses (owner request 2026-12-11): the Admin's own spending notebook with bill images.

Kept apart from payments, earnings, budgets, invoices and reports on purpose: only this
repository reads or writes the `expenses` and `expense_images` tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.database.connectivity import database_pool


@dataclass(frozen=True)
class ExpenseImageRow:
    id: UUID
    expense_id: UUID
    file_name: str
    storage_path: str
    mime_type: str
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True)
class ExpenseRow:
    id: UUID
    spent_on: date
    cause: str
    amount: Decimal
    currency: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ExpenseTotals:
    month_total: Decimal
    month_count: int
    year_total: Decimal
    all_total: Decimal


_SELECT = """
    SELECT e.id, e.spent_on, e.cause, e.amount, e.currency, COALESCE(u.name, ''),
           e.created_at, e.updated_at
    FROM expenses e LEFT JOIN users u ON u.id = e.created_by_id
"""


class ExpenseRepository:
    def settings(self, company_id: UUID) -> tuple[str, str]:
        """The company's currency and time zone (for "this month")."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT COALESCE(NULLIF(d.currency,''),'INR'), "
                "COALESCE(NULLIF(d.timezone,''), NULLIF(c.timezone,''), 'UTC') "
                "FROM companies c LEFT JOIN company_tenant_defaults d ON d.company_id=c.id "
                "WHERE c.id=%s",
                (company_id,),
            )
            row = cursor.fetchone()
            return (str(row[0]), str(row[1])) if row else ("INR", "UTC")

    def find(
        self, company_id: UUID, start: date | None, end: date | None, search: str
    ) -> list[ExpenseRow]:
        clauses = ["e.company_id = %(company)s"]
        params: dict[str, Any] = {"company": company_id}
        if start is not None and end is not None:
            clauses.append("e.spent_on >= %(start)s AND e.spent_on < %(end)s")
            params.update(start=start, end=end)
        if search:
            clauses.append("e.cause ILIKE %(search)s")
            params["search"] = f"%{search}%"
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"{_SELECT} WHERE {' AND '.join(clauses)} "
                "ORDER BY e.spent_on DESC, e.created_at DESC LIMIT 1000",
                params,
            )
            return [ExpenseRow(*row) for row in cursor.fetchall()]

    def get(self, company_id: UUID, expense_id: UUID) -> ExpenseRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"{_SELECT} WHERE e.company_id = %s AND e.id = %s", (company_id, expense_id)
            )
            row = cursor.fetchone()
            return ExpenseRow(*row) if row else None

    def totals(
        self, company_id: UUID, month_start: date, month_end: date, year: int
    ) -> ExpenseTotals:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                  COALESCE(SUM(amount) FILTER (
                    WHERE spent_on >= %(start)s AND spent_on < %(end)s), 0),
                  COUNT(*) FILTER (WHERE spent_on >= %(start)s AND spent_on < %(end)s),
                  COALESCE(SUM(amount) FILTER (WHERE EXTRACT(YEAR FROM spent_on) = %(year)s), 0),
                  COALESCE(SUM(amount), 0)
                FROM expenses WHERE company_id = %(company)s
                """,
                {"company": company_id, "start": month_start, "end": month_end, "year": year},
            )
            row = cursor.fetchone()
            assert row is not None
            return ExpenseTotals(Decimal(row[0]), int(row[1]), Decimal(row[2]), Decimal(row[3]))

    def images(self, company_id: UUID, expense_ids: list[UUID]) -> list[ExpenseImageRow]:
        if not expense_ids:
            return []
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, expense_id, file_name, storage_path, mime_type, size_bytes, created_at "
                "FROM expense_images WHERE company_id = %s AND expense_id = ANY(%s) "
                "ORDER BY created_at, id",
                (company_id, expense_ids),
            )
            return [ExpenseImageRow(*row) for row in cursor.fetchall()]

    def create(
        self,
        company_id: UUID,
        actor_id: UUID,
        spent_on: date,
        cause: str,
        amount: Decimal,
        currency: str,
    ) -> UUID:
        expense_id = uuid4()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO expenses (id, company_id, spent_on, cause, amount, currency, "
                "created_by_id, created_at, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), NOW())",
                (expense_id, company_id, spent_on, cause, amount, currency, actor_id),
            )
        return expense_id

    def update(
        self, company_id: UUID, expense_id: UUID, spent_on: date, cause: str, amount: Decimal
    ) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE expenses SET spent_on = %s, cause = %s, amount = %s, updated_at = NOW() "
                "WHERE company_id = %s AND id = %s",
                (spent_on, cause, amount, company_id, expense_id),
            )
            return bool(cursor.rowcount)

    def add_image(
        self,
        company_id: UUID,
        expense_id: UUID,
        actor_id: UUID,
        file_name: str,
        storage_path: str,
        mime_type: str,
        size_bytes: int,
        limit: int,
    ) -> bool:
        """Adds the image only while the expense has fewer than `limit` (checked under a lock)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM expenses WHERE company_id = %s AND id = %s FOR UPDATE",
                (company_id, expense_id),
            )
            if cursor.fetchone() is None:
                return False
            cursor.execute(
                "SELECT COUNT(*) FROM expense_images WHERE expense_id = %s", (expense_id,)
            )
            row = cursor.fetchone()
            if row is not None and int(row[0]) >= limit:
                return False
            cursor.execute(
                "INSERT INTO expense_images (id, company_id, expense_id, file_name, storage_path, "
                "mime_type, size_bytes, uploaded_by_id, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())",
                (
                    uuid4(),
                    company_id,
                    expense_id,
                    file_name,
                    storage_path,
                    mime_type,
                    size_bytes,
                    actor_id,
                ),
            )
            cursor.execute("UPDATE expenses SET updated_at = NOW() WHERE id = %s", (expense_id,))
            return True

    def delete_image(
        self, company_id: UUID, expense_id: UUID, image_id: UUID
    ) -> ExpenseImageRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM expense_images WHERE company_id = %s AND expense_id = %s AND id = %s "
                "RETURNING id, expense_id, file_name, storage_path, mime_type, size_bytes, "
                "created_at",
                (company_id, expense_id, image_id),
            )
            row = cursor.fetchone()
            return ExpenseImageRow(*row) if row else None

    def delete(self, company_id: UUID, expense_id: UUID) -> list[str] | None:
        """Deletes the expense and its image rows; returns the image files to remove."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT storage_path FROM expense_images WHERE company_id = %s AND expense_id = %s",
                (company_id, expense_id),
            )
            paths = [str(row[0]) for row in cursor.fetchall()]
            cursor.execute(
                "DELETE FROM expenses WHERE company_id = %s AND id = %s", (company_id, expense_id)
            )
            return paths if cursor.rowcount else None
