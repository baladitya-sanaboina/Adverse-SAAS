"""Task drafts (owner request 2026-12-03)."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError
from app.services.task_draft_service import (
    DraftRow,
    DraftSave,
    DraftValues,
    TaskDraftService,
)

COMPANY = uuid4()
CLIENT = uuid4()
SERVICE = uuid4()


def context(role: str = "COMPANY_ADMIN") -> AuthContext:
    now = datetime.now(UTC)
    return AuthContext(
        user_id=uuid4(),
        role=role,
        company_id=COMPANY,
        user_type="company",
        session_id=uuid4(),
        issued_at=now,
        expires_at=now,
    )


class FakeDrafts:
    def __init__(self) -> None:
        self.rows: dict[UUID, DraftRow] = {}

    def all(self, company_id: UUID) -> list[DraftRow]:
        return list(self.rows.values())

    def get(self, company_id: UUID, draft_id: UUID) -> DraftRow | None:
        return self.rows.get(draft_id)

    def client_in_company(self, company_id: UUID, client_id: UUID) -> bool:
        return client_id == CLIENT

    def service_in_company(self, company_id: UUID, service_id: UUID) -> bool:
        return service_id == SERVICE

    def save(self, company_id, draft_id, by, values, client_id, service_id, due, entry_id):  # type: ignore[no-untyped-def]
        draft_id = draft_id or uuid4()
        self.rows[draft_id] = DraftRow(
            draft_id,
            values.title,
            client_id,
            "Client" if client_id else None,
            service_id,
            "Reel" if service_id else None,
            due,
            entry_id,
            values.model_dump(),
            datetime.now(UTC),
        )
        return draft_id

    def delete(self, company_id: UUID, draft_id: UUID) -> None:
        self.rows.pop(draft_id, None)


class FakeCalendar:
    def __init__(self) -> None:
        self.entries: dict[UUID, dict[str, Any]] = {}

    def create(
        self, company_id: UUID, client_id: UUID, actor: UUID, values: dict[str, Any]
    ) -> UUID:
        entry = uuid4()
        self.entries[entry] = dict(values, client_id=client_id)
        return entry

    def update(self, company_id: UUID, entry_id: UUID, values: dict[str, Any]) -> None:
        self.entries[entry_id].update(values)

    def get(self, company_id: UUID, entry_id: UUID) -> Any:
        return SimpleNamespace(id=entry_id) if entry_id in self.entries else None

    def delete(self, company_id: UUID, entry_id: UUID) -> bool:
        return self.entries.pop(entry_id, None) is not None


class DraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self.drafts = FakeDrafts()
        self.calendar = FakeCalendar()
        self.service = TaskDraftService(self.drafts, self.calendar)  # type: ignore[arg-type]
        self.admin = context()

    def test_only_the_admin_keeps_drafts(self) -> None:
        with self.assertRaises(AuthenticationError):
            self.service.drafts(context("COMPANY_MANAGER"))

    def test_a_draft_shows_in_the_calendar_once_it_has_client_service_and_date(self) -> None:
        draft = self.service.save(self.admin, DraftSave(values=DraftValues(title="Reel idea")))
        self.assertIsNone(draft.calendar_entry_id)
        self.assertEqual(self.calendar.entries, {})
        full = DraftValues(
            title="Reel idea", client_id=str(CLIENT), service_id=str(SERVICE), due_date="2026-12-10"
        )
        draft = self.service.save(self.admin, DraftSave(id=draft.id, values=full))
        assert draft.calendar_entry_id is not None
        self.assertEqual(
            self.calendar.entries[draft.calendar_entry_id]["title"], "Draft · Reel idea"
        )
        again = self.service.save(
            self.admin, DraftSave(id=draft.id, values=full.model_copy(update={"title": "Better"}))
        )
        self.assertEqual(again.calendar_entry_id, draft.calendar_entry_id)
        self.assertEqual(self.calendar.entries[draft.calendar_entry_id]["title"], "Draft · Better")

    def test_deleting_a_draft_removes_its_entry_unless_a_task_took_it(self) -> None:
        full = DraftValues(
            title="X", client_id=str(CLIENT), service_id=str(SERVICE), due_date="2026-12-10"
        )
        one = self.service.save(self.admin, DraftSave(values=full))
        two = self.service.save(self.admin, DraftSave(values=full))
        self.service.delete(self.admin, one.id)
        self.assertNotIn(one.calendar_entry_id, self.calendar.entries)
        self.service.delete(self.admin, two.id, keep_entry=True)
        self.assertIn(two.calendar_entry_id, self.calendar.entries)
        self.assertEqual(self.service.drafts(self.admin).items, [])

    def test_unknown_client_is_not_kept(self) -> None:
        draft = self.service.save(
            self.admin, DraftSave(values=DraftValues(title="X", client_id=str(uuid4())))
        )
        self.assertIsNone(draft.client_id)


if __name__ == "__main__":
    unittest.main()
