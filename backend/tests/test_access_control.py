"""Access Control (owner request 2026-12-03)."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.schemas.authentication import AuthContext
from app.services import access_catalog
from app.services.access_control_service import (
    AccessChange,
    AccessControlService,
    PersonRow,
    SettingRow,
)
from app.services.authentication_service import AuthenticationError

COMPANY = uuid4()


def context(role: str, user: UUID | None = None) -> AuthContext:
    now = datetime.now(UTC)
    return AuthContext(
        user_id=user or uuid4(),
        role=role,
        company_id=COMPANY,
        user_type="company",
        session_id=uuid4(),
        issued_at=now,
        expires_at=now,
    )


class FakeRepository:
    def __init__(self) -> None:
        self.rows: list[SettingRow] = []
        self.staff = {"MANAGER": [PersonRow(uuid4(), "Mona", "EMP-1", "m@x.in")]}

    def settings(self, company_id: UUID) -> list[SettingRow]:
        return list(self.rows)

    def values_for(self, company_id: UUID, role: str, user_id: UUID) -> list[SettingRow]:
        return [r for r in self.rows if r.role == role and r.user_id in (None, user_id)]

    def put(self, company_id, role, user_id, key, value, by) -> None:  # type: ignore[no-untyped-def]
        self.rows = [
            r for r in self.rows if not (r.role == role and r.key == key and r.user_id == user_id)
        ]
        if value is not None:
            self.rows.append(SettingRow(role, user_id, key, value))

    def reset(self, company_id: UUID, role: str, user_id: UUID) -> None:
        self.rows = [r for r in self.rows if not (r.role == role and r.user_id == user_id)]

    def people(self, company_id: UUID, role: str) -> list[PersonRow]:
        return self.staff.get(role, [])


class CatalogTests(unittest.TestCase):
    def test_defaults_change_nothing(self) -> None:
        for role in ("MANAGER", "EMPLOYEE", "CLIENT"):
            values = access_catalog.defaults(role)  # type: ignore[arg-type]
            for method, path in [
                ("GET", "/workspace/tasks"),
                ("POST", "/workspace/tasks/1/status"),
                ("POST", "/client-portal/calendar"),
                ("GET", "/chat/conversations"),
                ("GET", "/crm/leads"),
            ]:
                self.assertIsNone(access_catalog.refusal(role, values, method, path), (role, path))  # type: ignore[arg-type]

    def test_reviews_are_on_for_everyone_and_can_be_hidden(self) -> None:
        # Owner request 2026-12-11: Reviews for every role, on by default.
        for role, path in (
            ("MANAGER", "/workspace/reviews"),
            ("EMPLOYEE", "/workspace/reviews/abc"),
            ("CLIENT", "/client-portal/reviews"),
        ):
            values = access_catalog.defaults(role)  # type: ignore[arg-type]
            self.assertEqual(values["page.reviews"], "ON")
            self.assertIsNone(access_catalog.refusal(role, values, "GET", path))  # type: ignore[arg-type]
            hidden = {**values, "page.reviews": "OFF"}
            self.assertIsNotNone(access_catalog.refusal(role, hidden, "GET", path))  # type: ignore[arg-type]
        # Hiding Reviews leaves the Tasks page working.
        hidden = {**access_catalog.defaults("EMPLOYEE"), "page.reviews": "OFF"}
        self.assertIsNone(access_catalog.refusal("EMPLOYEE", hidden, "GET", "/workspace/tasks/1"))

    def test_hidden_page_refuses_its_api_only(self) -> None:
        values = {**access_catalog.defaults("MANAGER"), "page.crm": "OFF"}
        self.assertIn(
            "CRM is turned off",
            access_catalog.refusal("MANAGER", values, "GET", "/crm/leads") or "",
        )
        self.assertIsNone(access_catalog.refusal("MANAGER", values, "GET", "/clients"))
        self.assertIsNone(access_catalog.refusal("MANAGER", values, "GET", "/crmx"))

    def test_shared_api_stays_open_while_one_page_uses_it(self) -> None:
        values = {**access_catalog.defaults("MANAGER"), "page.earnings": "OFF"}
        self.assertIsNone(
            access_catalog.refusal("MANAGER", values, "GET", "/workspace/earnings/commission")
        )
        values["page.sheets"] = "OFF"
        self.assertIsNotNone(
            access_catalog.refusal("MANAGER", values, "GET", "/workspace/earnings/commission")
        )

    def test_view_level_blocks_writes_not_reads(self) -> None:
        values = {**access_catalog.defaults("EMPLOYEE"), "feature.tasks": "VIEW"}
        self.assertIsNone(access_catalog.refusal("EMPLOYEE", values, "GET", "/workspace/tasks/1"))
        self.assertIn(
            "Tasks access is view only",
            access_catalog.refusal("EMPLOYEE", values, "POST", "/workspace/tasks/1/status") or "",
        )
        self.assertIsNotNone(
            access_catalog.refusal("EMPLOYEE", values, "POST", "/workspace/tasks/1/comments")
        )
        self.assertIsNotNone(
            access_catalog.refusal("EMPLOYEE", values, "POST", "/workspace/tasks/1/changes")
        )
        self.assertIsNone(
            access_catalog.refusal("EMPLOYEE", values, "GET", "/workspace/tasks/1/changes/2/image")
        )

    def test_client_calendar_levels(self) -> None:
        edit = {**access_catalog.defaults("CLIENT"), "feature.content_calendar": "EDIT"}
        self.assertIsNotNone(
            access_catalog.refusal("CLIENT", edit, "POST", "/client-portal/calendar")
        )
        self.assertIsNotNone(
            access_catalog.refusal("CLIENT", edit, "DELETE", "/client-portal/calendar/x")
        )
        self.assertIsNone(
            access_catalog.refusal("CLIENT", edit, "PATCH", "/client-portal/calendar/x")
        )
        none = {**access_catalog.defaults("CLIENT"), "feature.content_calendar": "NONE"}
        self.assertIsNotNone(
            access_catalog.refusal("CLIENT", none, "GET", "/client-portal/calendar")
        )

    def test_chat_status_stays_open_when_chat_is_hidden(self) -> None:
        values = {**access_catalog.defaults("CLIENT"), "page.chat": "OFF"}
        self.assertIsNone(access_catalog.refusal("CLIENT", values, "PUT", "/chat/status"))
        self.assertIsNotNone(access_catalog.refusal("CLIENT", values, "GET", "/chat/conversations"))


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepository()
        self.service = AccessControlService(self.repo)  # type: ignore[arg-type]
        self.admin = context("COMPANY_ADMIN")

    def test_person_setting_wins_over_role_default(self) -> None:
        mona = self.repo.staff["MANAGER"][0].id
        self.service.change(self.admin, AccessChange(role="MANAGER", key="page.crm", value="OFF"))
        self.service.change(
            self.admin, AccessChange(role="MANAGER", user_id=mona, key="page.crm", value="ON")
        )
        self.assertEqual(self.service.values(context("COMPANY_MANAGER", mona))["page.crm"], "ON")
        self.assertEqual(self.service.values(context("COMPANY_MANAGER"))["page.crm"], "OFF")

    def test_check_refuses_with_a_clear_message(self) -> None:
        self.service.change(
            self.admin, AccessChange(role="CLIENT", key="page.billing", value="OFF")
        )
        with self.assertRaises(AuthenticationError) as raised:
            self.service.check(context("COMPANY_CLIENT"), "GET", "/client-portal/billing")
        self.assertEqual(raised.exception.status_code, 403)
        self.assertIn("Billing", raised.exception.detail)

    def test_admin_is_never_limited(self) -> None:
        self.service.change(self.admin, AccessChange(role="MANAGER", key="page.crm", value="OFF"))
        self.service.check(self.admin, "GET", "/crm/leads")
        self.assertEqual(self.service.values(self.admin), {})

    def test_only_admin_changes_and_values_are_checked(self) -> None:
        with self.assertRaises(AuthenticationError):
            self.service.change(
                context("COMPANY_MANAGER"),
                AccessChange(role="MANAGER", key="page.crm", value="OFF"),
            )
        with self.assertRaises(AuthenticationError):
            self.service.change(
                self.admin, AccessChange(role="MANAGER", key="page.crm", value="MAYBE")
            )
        with self.assertRaises(AuthenticationError):
            self.service.change(
                self.admin, AccessChange(role="MANAGER", key="page.nope", value="ON")
            )
        with self.assertRaises(AuthenticationError):
            self.service.change(
                self.admin,
                AccessChange(role="MANAGER", user_id=uuid4(), key="page.crm", value="OFF"),
            )

    def test_reset_puts_a_person_back_on_the_default(self) -> None:
        mona = self.repo.staff["MANAGER"][0].id
        self.service.change(
            self.admin, AccessChange(role="MANAGER", user_id=mona, key="page.mail", value="OFF")
        )
        overview = self.service.overview(self.admin)
        manager = next(role for role in overview.roles if role.role == "MANAGER")
        self.assertEqual(manager.people[0].overrides, {"page.mail": "OFF"})
        from app.services.access_control_service import AccessReset

        self.service.reset(self.admin, AccessReset(role="MANAGER", user_id=mona))
        self.assertEqual(self.service.values(context("COMPANY_MANAGER", mona))["page.mail"], "ON")


class AccessMailTests(unittest.TestCase):
    def test_people_hear_only_about_real_changes(self) -> None:
        sent: list[tuple[str, list[UUID], list[str]]] = []
        repo = FakeRepository()
        service = AccessControlService(
            repo,  # type: ignore[arg-type]
            mailer=lambda company, role, ids, lines, by: sent.append((role, ids, lines)),
        )
        admin = context("COMPANY_ADMIN")
        mona = repo.staff["MANAGER"][0].id
        service.change(admin, AccessChange(role="MANAGER", key="page.crm", value="OFF"))
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1], [mona])
        self.assertIn("CRM: Hide", sent[0][2][0])
        service.change(admin, AccessChange(role="MANAGER", key="page.crm", value="OFF"))
        self.assertEqual(len(sent), 1)  # nothing changed, no mail
        service.change(
            admin, AccessChange(role="MANAGER", user_id=mona, key="page.crm", value="ON")
        )
        self.assertEqual(len(sent), 2)
        self.assertIn("CRM: Show", sent[1][2][0])


if __name__ == "__main__":
    unittest.main()
