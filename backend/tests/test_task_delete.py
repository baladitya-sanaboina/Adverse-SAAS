"""Deleting a task (owner request 2026-11-28): Admin only, only tasks made on the Tasks page and
not yet delivered, and only with a 6-digit code mailed to the Admin's own Gmail."""

import unittest
from dataclasses import replace
from typing import Any
from unittest.mock import patch
from uuid import UUID

from app.services.authentication_service import AuthenticationError
from app.services.task_service import TaskService
from tests.test_task_service import (
    ADMIN,
    MANAGER,
    FakeAccess,
    FakeFinanceRepository,
    FakeTaskRepository,
    context,
)


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value.encode()

    def get(self, key: str) -> Any:
        return self.data.get(key)

    def delete(self, *keys: str) -> None:
        for key in keys:
            self.data.pop(key, None)

    def incr(self, key: str) -> int:
        self.data[key] = int(self.data.get(key, 0)) + 1
        return int(self.data[key])

    def expire(self, key: str, seconds: int) -> None:
        pass


class DeleteRepository(FakeTaskRepository):
    def __init__(self) -> None:
        super().__init__()
        self.source = "TASKS_PAGE"
        self.deleted: list[UUID] = []

    def task_source(self, company_id: UUID, task_id: UUID) -> str | None:  # type: ignore[override]
        return self.source if task_id == self.task.id else None

    def delete_task(self, company_id: UUID, task_id: UUID) -> list[str] | None:
        self.deleted.append(task_id)
        return []


class TaskDeleteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = DeleteRepository()
        self.service = TaskService(
            self.repo, FakeFinanceRepository(), access=FakeAccess()  # type: ignore[arg-type]
        )
        self.redis = FakeRedis()
        self.mails: list[dict[str, Any]] = []
        patches = [
            patch("app.services.task_service.validate_user_action_access", return_value=True),
            patch("app.services.realtime._redis", return_value=self.redis),
            patch("app.services.outbound_mail.user_email", return_value="owner@gmail.com"),
            patch(
                "app.services.outbound_mail.deliver",
                side_effect=lambda *args, **kwargs: self.mails.append(kwargs),
            ),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def mailed_code(self) -> str:
        return dict(self.mails[-1]["rows"])["Code"]

    def test_code_goes_to_the_admins_gmail_and_deletes_the_task(self) -> None:
        admin = context("COMPANY_ADMIN", ADMIN)
        sent = self.service.request_delete_code(admin, self.repo.task.id)
        self.assertEqual(self.mails[-1]["to_email"], "owner@gmail.com")
        self.assertTrue(sent.sent_to.endswith("@gmail.com"))
        self.assertNotIn("owner", sent.sent_to)
        with self.assertRaises(AuthenticationError) as wrong:
            self.service.delete_task_with_code(
                admin, self.repo.task.id, "000000" if self.mailed_code() != "000000" else "111111"
            )
        self.assertEqual(wrong.exception.code, "CODE_WRONG")
        self.assertEqual(self.repo.deleted, [])
        self.service.delete_task_with_code(admin, self.repo.task.id, self.mailed_code())
        self.assertEqual(self.repo.deleted, [self.repo.task.id])
        # A used code cannot be used again.
        with self.assertRaises(AuthenticationError) as reused:
            self.service.delete_task_with_code(admin, self.repo.task.id, self.mailed_code())
        self.assertEqual(reused.exception.code, "CODE_EXPIRED")

    def test_calendar_tasks_and_delivered_videos_cannot_be_deleted(self) -> None:
        admin = context("COMPANY_ADMIN", ADMIN)
        self.repo.source = "CALENDAR"
        with self.assertRaises(AuthenticationError) as calendar:
            self.service.request_delete_code(admin, self.repo.task.id)
        self.assertEqual(calendar.exception.code, "TASK_FROM_CALENDAR")
        self.repo.source = "TASKS_PAGE"
        self.repo.task = replace(self.repo.task, status="APPROVED")
        with self.assertRaises(AuthenticationError) as delivered:
            self.service.request_delete_code(admin, self.repo.task.id)
        self.assertEqual(delivered.exception.code, "TASK_DELIVERED")
        self.assertEqual(self.mails, [])

    def test_only_the_admin_and_only_with_a_gmail(self) -> None:
        with self.assertRaises(AuthenticationError) as manager:
            self.service.request_delete_code(context("COMPANY_MANAGER", MANAGER), self.repo.task.id)
        self.assertEqual(manager.exception.status_code, 403)
        with patch("app.services.outbound_mail.user_email", return_value="admin@adverseindia.com"):
            with self.assertRaises(AuthenticationError) as internal:
                self.service.request_delete_code(context("COMPANY_ADMIN", ADMIN), self.repo.task.id)
        self.assertEqual(internal.exception.code, "GMAIL_REQUIRED")

    def test_five_wrong_tries_end_the_code(self) -> None:
        admin = context("COMPANY_ADMIN", ADMIN)
        self.service.request_delete_code(admin, self.repo.task.id)
        good = self.mailed_code()
        bad = "000000" if good != "000000" else "111111"
        for _ in range(5):
            with self.assertRaises(AuthenticationError):
                self.service.delete_task_with_code(admin, self.repo.task.id, bad)
        with self.assertRaises(AuthenticationError) as locked:
            self.service.delete_task_with_code(admin, self.repo.task.id, good)
        self.assertEqual(locked.exception.code, "CODE_EXPIRED")
        self.assertEqual(self.repo.deleted, [])


if __name__ == "__main__":
    unittest.main()
