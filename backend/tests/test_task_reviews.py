"""Approve or ask for changes on submitted work (owner decisions 2026-12-08)."""

import unittest
from dataclasses import replace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

from test_task_service import (
    ADMIN,
    CLIENT,
    COMPANY,
    EMPLOYEE,
    MANAGER,
    OTHER_MANAGER,
    FakeAccess,
    FakeFinanceRepository,
    FakeTaskRepository,
    allow_all,
    context,
)

from app.repositories.task_change_repository import ChangeRow, NewChange
from app.repositories.task_repository import ClientRef, SubmissionVersionRow
from app.schemas.production import TaskStatusChangeRequest
from app.services.authentication_service import AuthenticationError
from app.services.production_rules import allowed_transitions
from app.services.task_events import NoTaskEvents
from app.services.task_review_service import ChangeInput, TaskReviewService
from app.services.task_service import TaskService

CLIENT_USER = uuid4()
PHONE = "919392513422"


class ReviewTaskRepository(FakeTaskRepository):
    changes: "FakeChanges"
    versions: list[SubmissionVersionRow]

    def get_client_for_user(self, company_id: UUID, user_id: UUID) -> ClientRef | None:
        if user_id == CLIENT_USER:
            return ClientRef(CLIENT, "Client B", "CLI-B", "ACTIVE")
        return None

    def mutate_task(self, company_id: UUID, task_id: UUID, actor_id: UUID, plan: Any) -> None:
        old = self.task.status
        super().mutate_task(company_id, task_id, actor_id, plan)
        if old != self.task.status and self.task.status == "SUBMITTED":
            self.versions.insert(
                0,
                SubmissionVersionRow(
                    self.task.submission_version,
                    self.task.submission_url,
                    self.task.submitted_at or self.task.created_at,
                    None,
                ),
            )
        if self.applied and self.applied.change_request is not None:
            change_id, change = self.applied.change_request
            self.changes.add(company_id, task_id, change_id, change)
        if old != self.task.status and self.task.status in ("APPROVED", "COMPLETED", "SUBMITTED"):
            self.changes.resolve_open(company_id, task_id)
        if (
            old != self.task.status
            and self.task.status in ("APPROVED", "COMPLETED")
            and self.versions
        ):
            self.versions[0] = replace(self.versions[0], approved_at=self.task.approved_at)
        self.task = replace(self.task, **self.round_fields())

    def submission_versions(self, company_id: UUID, task_id: UUID) -> list[SubmissionVersionRow]:
        return self.versions

    def round_fields(self) -> dict[str, Any]:
        return {}


class FakeChanges:
    def __init__(self, repo: ReviewTaskRepository) -> None:
        self.rows: list[ChangeRow] = []
        self.repo = repo
        repo.changes = self
        repo.versions = []
        repo.round_fields = self.round_fields  # type: ignore[method-assign]

    def round_fields(self) -> dict[str, Any]:
        rounds = [row.round for row in self.rows]
        return {
            "change_round": max(rounds, default=0),
            "changes_open": any(row.resolved_at is None for row in self.rows),
        }

    def _sync(self) -> None:
        self.repo.task = replace(self.repo.task, **self.round_fields())

    def add(self, company_id: UUID, task_id: UUID, change_id: UUID, change: NewChange) -> UUID:
        row = ChangeRow(
            change_id,
            task_id,
            change.round,
            change.requested_by_id,
            "Someone",
            change.requested_by_role,
            change.body,
            change.video_timestamp,
            change.voice_path,
            change.voice_mime,
            change.voice_seconds,
            None,
            change.image_path,
            change.image_mime,
            change.image_name,
            self.repo.task.created_at,
            None,
            change.submission_version,
        )
        self.rows.append(row)
        self._sync()
        return row.id

    def list_for_task(self, task_id: UUID) -> list[ChangeRow]:
        return list(self.rows)

    def resolve_open(self, company_id: UUID, task_id: UUID) -> int:
        open_rows = [row for row in self.rows if row.resolved_at is None]
        self.rows = [
            replace(row, resolved_at=row.created_at) if row.resolved_at is None else row
            for row in self.rows
        ]
        self._sync()
        return len(open_rows)

    def user_name(self, user_id: UUID) -> str | None:
        return "Admin A" if user_id == ADMIN else "Client B"

    def client_review_task_ids(self, company_id: UUID, client_id: UUID) -> list[UUID]:
        task = self.repo.task
        return [task.id] if task.status in ("SUBMITTED", "REVIEW") else []

    def task_for_client_phone(self, task_id: UUID, phone: str) -> tuple[UUID, UUID] | None:
        return (COMPANY, CLIENT_USER) if phone == PHONE else None


class RecordingEvents(NoTaskEvents):
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def changes_requested(self, *args: object, **kwargs: object) -> None:
        self.calls.append(("changes", args, kwargs))

    def status_changed(self, *args: object, **kwargs: object) -> None:
        self.calls.append(("status", args, kwargs))


@patch("app.services.task_service.validate_user_action_access", allow_all)
class TaskReviewTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = ReviewTaskRepository()
        self.repo.task = replace(
            self.repo.task,
            status="SUBMITTED",
            assignee_user_id=EMPLOYEE,
            assignee_type="EMPLOYEE",
            monitor_user_id=MANAGER,
        )
        self.changes = FakeChanges(self.repo)
        self.events = RecordingEvents()
        self.access = FakeAccess()
        tasks = TaskService(
            self.repo,  # type: ignore[arg-type]
            FakeFinanceRepository(),  # type: ignore[arg-type]
            events=self.events,
            access=self.access,  # type: ignore[arg-type]
            changes=self.changes,  # type: ignore[arg-type]
        )
        tasks._cover_by_package = lambda *args: None  # type: ignore[method-assign]
        self.tasks = tasks
        self.service = TaskReviewService(tasks, self.changes)  # type: ignore[arg-type]
        self.id = self.repo.task.id

    def test_client_changes_move_submitted_work_to_review_as_round_one(self) -> None:
        self.service.request_changes_client(
            context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("Change the text", "0:42")
        )
        self.assertEqual(self.repo.task.status, "REVIEW")
        self.assertEqual([row.round for row in self.changes.rows], [1])
        self.assertEqual(self.changes.rows[0].video_timestamp, "0:42")
        kind, args, _ = self.events.calls[-1]
        self.assertEqual(kind, "changes")
        self.assertTrue(args[4])  # by the client
        self.assertIn("At 0:42: Change the text", args[5])

    def test_more_notes_join_the_open_round(self) -> None:
        client = context("COMPANY_CLIENT", CLIENT_USER)
        self.service.request_changes_client(client, self.id, ChangeInput("One"))
        self.service.request_changes_admin(
            context("COMPANY_ADMIN", ADMIN), self.id, ChangeInput("Two")
        )
        self.assertEqual([row.round for row in self.changes.rows], [1, 1])
        self.assertEqual(self.repo.task.status, "REVIEW")

    def test_an_empty_note_is_refused(self) -> None:
        with self.assertRaises(AuthenticationError) as error:
            self.service.request_changes_client(
                context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("  ")
            )
        self.assertEqual(error.exception.code, "CHANGES_EMPTY")

    def test_another_clients_login_cannot_touch_the_video(self) -> None:
        with self.assertRaises(AuthenticationError) as error:
            self.service.request_changes_client(
                context("COMPANY_CLIENT", uuid4()), self.id, ChangeInput("x")
            )
        self.assertEqual(error.exception.status_code, 404)

    def test_only_the_manager_or_admin_asks_for_changes_not_the_assignee(self) -> None:
        with self.assertRaises(AuthenticationError) as error:
            self.service.request_changes_worker(
                context("COMPANY_EMPLOYEE", EMPLOYEE), self.id, ChangeInput("x")
            )
        self.assertEqual(error.exception.code, "CHANGES_NOT_ALLOWED")
        self.service.request_changes_worker(
            context("COMPANY_MANAGER", MANAGER), self.id, ChangeInput("Fix the colour")
        )
        self.assertEqual(self.changes.rows[0].requested_by_role, "MANAGER")

    def test_changes_only_on_work_waiting_for_review(self) -> None:
        self.repo.task = replace(self.repo.task, status="IN_PROGRESS")
        with self.assertRaises(AuthenticationError) as error:
            self.service.request_changes_client(
                context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("x")
            )
        self.assertEqual(error.exception.code, "NOT_WAITING_FOR_REVIEW")

    def test_assignee_resubmits_from_review_and_the_round_closes(self) -> None:
        from app.schemas.production import TaskStatusChangeRequest

        employee = context("COMPANY_EMPLOYEE", EMPLOYEE)
        self.service.request_changes_client(
            context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("Shorter intro")
        )
        detail = self.tasks.get_worker_task(employee, self.id)
        self.assertEqual(detail.allowed_statuses, ["SUBMITTED"])
        self.assertTrue(detail.changes_open)
        self.assertEqual(len(detail.changes), 1)
        self.tasks.change_status_worker(
            employee,
            self.id,
            TaskStatusChangeRequest(status="SUBMITTED", submission_url="https://drive/x"),
        )
        self.assertEqual(self.repo.task.status, "SUBMITTED")
        self.assertFalse(self.repo.task.changes_open)
        self.assertIsNone(self.repo.task.client_reminded_at)

    def test_review_without_open_changes_stays_closed_to_the_assignee(self) -> None:
        self.assertEqual(allowed_transitions("ASSIGNEE", "REVIEW", True), [])
        self.assertEqual(allowed_transitions("ASSIGNEE", "REVIEW", True, True), ["SUBMITTED"])
        self.assertIn("SUBMITTED", allowed_transitions("MONITOR", "REVIEW", True, True))

    def test_client_approves_and_money_events_run(self) -> None:
        self.service.approve_client(context("COMPANY_CLIENT", CLIENT_USER), self.id)
        self.assertEqual(self.repo.task.status, "APPROVED")
        kind, _, kwargs = self.events.calls[-1]
        self.assertEqual(kind, "status")
        self.assertTrue(kwargs["by_client"])
        with self.assertRaises(AuthenticationError) as error:
            self.service.approve_client(context("COMPANY_CLIENT", CLIENT_USER), self.id)
        self.assertEqual(error.exception.code, "NOT_WAITING_FOR_REVIEW")

    def test_feedback_and_approval_are_bound_to_the_displayed_version(self) -> None:
        self.repo.task = replace(
            self.repo.task, submission_version=1, submission_url="https://example.test/v1"
        )
        self.repo.versions = [
            SubmissionVersionRow(1, "https://example.test/v1", self.repo.task.created_at, None),
        ]
        client = context("COMPANY_CLIENT", CLIENT_USER)
        self.service.request_changes_client(
            client, self.id, ChangeInput("First version caption", submission_version=1)
        )
        self.assertEqual(self.changes.rows[0].submission_version, 1)
        self.tasks.change_status_admin(
            context("COMPANY_ADMIN", ADMIN),
            self.id,
            TaskStatusChangeRequest(status="SUBMITTED", submission_url="https://example.test/v2"),
        )
        for action in (
            lambda: self.service.approve_client(client, self.id, 1),
            lambda: self.service.request_changes_client(
                client, self.id, ChangeInput("Old feedback", submission_version=1)
            ),
        ):
            with self.assertRaises(AuthenticationError) as stale:
                action()
            self.assertEqual(stale.exception.code, "SUBMISSION_CHANGED")
        self.service.approve_client(client, self.id, 2)
        self.assertEqual(self.repo.task.status, "APPROVED")
        self.assertIsNotNone(self.repo.versions[0].approved_at)
        self.assertIsNone(self.repo.versions[1].approved_at)

    def test_client_sees_only_their_own_notes(self) -> None:
        self.service.request_changes_admin(
            context("COMPANY_ADMIN", ADMIN), self.id, ChangeInput("Internal: fix audio")
        )
        self.service.request_changes_client(
            context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("Brighter please")
        )
        items = self.service.client_reviews(context("COMPANY_CLIENT", CLIENT_USER)).items
        self.assertEqual([change.body for change in items[0].changes], ["Brighter please"])
        dumped = items[0].model_dump_json()
        for hidden in ('"400.00"', '"300.00"', '"Manager X"', '"client_price"', '"commission"'):
            self.assertNotIn(hidden, dumped)

    def test_whatsapp_buttons_act_only_for_the_tasks_own_client(self) -> None:
        self.assertIsNone(self.service.whatsapp_button("911111111111", "APPROVE", self.id))
        reply = self.service.whatsapp_button(PHONE, "CHANGES", self.id)
        assert reply is not None
        self.assertIn(f"/reviews?task={self.id}", reply)
        self.assertEqual(self.repo.task.status, "SUBMITTED")
        reply = self.service.whatsapp_button(PHONE, "APPROVE", self.id)
        assert reply is not None
        self.assertIn("approved", reply)
        self.assertEqual(self.repo.task.status, "APPROVED")

    def test_other_staff_cannot_see_a_task_they_are_not_on(self) -> None:
        with self.assertRaises(AuthenticationError):
            self.service.request_changes_worker(
                context("COMPANY_MANAGER", OTHER_MANAGER), self.id, ChangeInput("x")
            )


if __name__ == "__main__":
    unittest.main()
