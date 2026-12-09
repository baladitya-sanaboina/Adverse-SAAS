"""Task drafts (owner request 2026-12-03).

A task form the Admin leaves without saving is kept as a draft. Drafts show at the top of the
Pending column; opening one fills the form again, saving it makes the real task, and deleting it
removes it for good (it never goes to Cancelled). A draft with a client, a service and a date also
has a "Draft" entry in that client's content calendar, so both stay in step; when the draft
becomes a task, the task takes over that same entry.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.database.connectivity import database_pool
from app.repositories.calendar_repository import CalendarRepository
from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError

logger = logging.getLogger(__name__)
DRAFT_PREFIX = "Draft · "


class DraftValues(BaseModel):
    """The task form as it was left; every field is optional in a draft."""

    client_id: str = ""
    service_id: str = ""
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=5000)
    priority: str = "MEDIUM"
    due_date: str = ""
    recording_status: Literal["", "recorded", "unrecorded"] = ""
    estimate_minutes: str = Field(default="", max_length=12)
    assignee_user_id: str = ""
    monitor_user_id: str = ""
    client_price: str = ""
    client_price_reason: str = Field(default="", max_length=500)
    commission: str = ""
    commission_reason: str = Field(default="", max_length=500)


class DraftSave(BaseModel):
    id: UUID | None = None
    values: DraftValues


class DraftOut(BaseModel):
    id: UUID
    title: str
    client_id: UUID | None
    client_name: str | None
    service_name: str | None
    due_date: date | None
    calendar_entry_id: UUID | None
    values: DraftValues
    updated_at: datetime


class DraftList(BaseModel):
    items: list[DraftOut]


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value) if value else None
    except ValueError:
        return None


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


@dataclass(frozen=True)
class DraftRow:
    id: UUID
    title: str
    client_id: UUID | None
    client_name: str | None
    service_id: UUID | None
    service_name: str | None
    due_date: date | None
    calendar_entry_id: UUID | None
    data: dict[str, Any]
    updated_at: datetime


_SELECT = """
    SELECT d.id, d.title, d.client_id, c.name, d.service_id, s.name, d.due_date,
           d.calendar_entry_id, d.data, d.updated_at
    FROM task_drafts d
    LEFT JOIN clients c ON c.id = d.client_id
    LEFT JOIN company_services s ON s.id = d.service_id
"""


class DraftRepository:
    def all(self, company_id: UUID) -> list[DraftRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                _SELECT + " WHERE d.company_id=%s ORDER BY d.updated_at DESC", (company_id,)
            )
            return [DraftRow(*row) for row in cursor.fetchall()]

    def get(self, company_id: UUID, draft_id: UUID) -> DraftRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(_SELECT + " WHERE d.company_id=%s AND d.id=%s", (company_id, draft_id))
            row = cursor.fetchone()
            return DraftRow(*row) if row else None

    def client_in_company(self, company_id: UUID, client_id: UUID) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM clients WHERE company_id=%s AND id=%s", (company_id, client_id)
            )
            return cursor.fetchone() is not None

    def service_in_company(self, company_id: UUID, service_id: UUID) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM company_services WHERE company_id=%s AND id=%s",
                (company_id, service_id),
            )
            return cursor.fetchone() is not None

    def save(
        self,
        company_id: UUID,
        draft_id: UUID | None,
        by: UUID,
        values: DraftValues,
        client_id: UUID | None,
        service_id: UUID | None,
        due: date | None,
        entry_id: UUID | None,
    ) -> UUID:
        data = json.dumps(values.model_dump())
        title = values.title.strip()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            if draft_id is None:
                cursor.execute(
                    "INSERT INTO task_drafts (company_id, created_by_id, client_id, service_id, "
                    "title, due_date, data, calendar_entry_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s) RETURNING id",
                    (company_id, by, client_id, service_id, title, due, data, entry_id),
                )
            else:
                cursor.execute(
                    "UPDATE task_drafts SET client_id=%s, service_id=%s, title=%s, due_date=%s, "
                    "data=%s::jsonb, calendar_entry_id=%s, updated_at=NOW() "
                    "WHERE company_id=%s AND id=%s RETURNING id",
                    (client_id, service_id, title, due, data, entry_id, company_id, draft_id),
                )
            row = cursor.fetchone()
            if row is None:
                raise AuthenticationError(404, "DRAFT_NOT_FOUND", "That draft no longer exists.")
            return UUID(str(row[0]))

    def delete(self, company_id: UUID, draft_id: UUID) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM task_drafts WHERE company_id=%s AND id=%s", (company_id, draft_id)
            )


class TaskDraftService:
    def __init__(
        self,
        repository: DraftRepository | None = None,
        calendar: CalendarRepository | None = None,
    ) -> None:
        self.repository = repository or DraftRepository()
        self.calendar = calendar or CalendarRepository()

    @staticmethod
    def _admin(context: AuthContext) -> UUID:
        if context.role != "COMPANY_ADMIN" or context.company_id is None:
            raise AuthenticationError(
                403, "COMPANY_ADMIN_REQUIRED", "Only the Company Admin keeps task drafts."
            )
        return context.company_id

    @staticmethod
    def _out(row: DraftRow) -> DraftOut:
        return DraftOut(
            id=row.id,
            title=row.title,
            client_id=row.client_id,
            client_name=row.client_name,
            service_name=row.service_name,
            due_date=row.due_date,
            calendar_entry_id=row.calendar_entry_id,
            values=DraftValues(**(row.data or {})),
            updated_at=row.updated_at,
        )

    def drafts(self, context: AuthContext) -> DraftList:
        company_id = self._admin(context)
        return DraftList(items=[self._out(row) for row in self.repository.all(company_id)])

    def save(self, context: AuthContext, request: DraftSave) -> DraftOut:
        company_id = self._admin(context)
        values = request.values
        client_id = _uuid(values.client_id)
        if client_id and not self.repository.client_in_company(company_id, client_id):
            client_id = None
        service_id = _uuid(values.service_id)
        if service_id and not self.repository.service_in_company(company_id, service_id):
            service_id = None
        due = _date(values.due_date)
        old = self.repository.get(company_id, request.id) if request.id else None
        if request.id and old is None:
            raise AuthenticationError(404, "DRAFT_NOT_FOUND", "That draft no longer exists.")
        entry_id = self._sync_calendar(
            company_id, context.user_id, old, client_id, service_id, due, values
        )
        draft_id = self.repository.save(
            company_id, request.id, context.user_id, values, client_id, service_id, due, entry_id
        )
        saved = self.repository.get(company_id, draft_id)
        assert saved is not None
        return self._out(saved)

    def delete(self, context: AuthContext, draft_id: UUID, keep_entry: bool = False) -> None:
        """Delete for good. `keep_entry`: the draft became a task that took over its calendar
        entry, so the entry stays."""
        company_id = self._admin(context)
        row = self.repository.get(company_id, draft_id)
        if row is None:
            return
        self.repository.delete(company_id, draft_id)
        if row.calendar_entry_id and not keep_entry:
            try:
                self.calendar.delete(company_id, row.calendar_entry_id)
            except Exception:  # noqa: BLE001 - the draft is gone either way
                logger.warning("Could not remove the draft's calendar entry", exc_info=True)

    def _sync_calendar(
        self,
        company_id: UUID,
        actor: UUID,
        old: DraftRow | None,
        client_id: UUID | None,
        service_id: UUID | None,
        due: date | None,
        values: DraftValues,
    ) -> UUID | None:
        """Keep the draft's "Draft" calendar entry in step. Never raises."""
        entry_id = old.calendar_entry_id if old else None
        try:
            if entry_id and old is not None and old.client_id != client_id:
                self.calendar.delete(company_id, entry_id)
                entry_id = None
            if not (client_id and service_id and due):
                if entry_id:
                    self.calendar.delete(company_id, entry_id)
                return None
            fields: dict[str, Any] = {
                "service_id": service_id,
                "entry_date": due,
                "title": (DRAFT_PREFIX + (values.title.strip() or "Untitled"))[:200],
                "notes": values.description.strip()[:2000],
            }
            if values.recording_status:
                fields["recorded"] = values.recording_status == "recorded"
            if entry_id and self.calendar.get(company_id, entry_id) is not None:
                self.calendar.update(company_id, entry_id, fields)
                return entry_id
            return self.calendar.create(company_id, client_id, actor, fields)
        except Exception:  # noqa: BLE001 - a draft is saved even if the calendar could not follow
            logger.warning("Could not keep the draft's calendar entry in step", exc_info=True)
            return entry_id


task_draft_service = TaskDraftService()
