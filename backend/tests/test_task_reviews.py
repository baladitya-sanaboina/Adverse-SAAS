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
from app.repositories.task_repository import (
    ClientRef,
    DuplicateSubmissionLink,
    SubmissionVersionRow,
)
from app.schemas.production import TaskStatusChangeRequest, TaskVideoLinkUpdate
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
        mutation = plan(self.task)
        # Same rule as the repository: a new submission's link, otherwise the draft link.
        url = mutation.updates.get(
            "submission_url" if "submission_version" in mutation.updates else "draft_video_url"
        )
        if url and url != "N/A" and any(version.url == url for version in self.versions):
            raise DuplicateSubmissionLink()
        super().mutate_task(company_id, task_id, actor_id, lambda _: mutation)
        if old != self.task.status and self.task.status == "SUBMITTED":
            self.task = replace(self.task, versioned_submission_url=self.task.submission_url)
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
        if old != self.task.status and self.task.status in ("SUBMITTED", "APPROVED", "COMPLETED"):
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

    def review_tasks(
        self, company_id: UUID, user_id: UUID | None, approved_limit: int = 30
    ) -> list[tuple[Any, int]]:
        """Mirrors the SQL scope: the whole company for the Admin, otherwise assignee/monitor."""
        self.review_scope = user_id
        task = self.task
        if user_id is not None and user_id not in (task.assignee_user_id, task.monitor_user_id):
            return []
        return [(task, sum(1 for row in self.changes.rows if row.resolved_at is None))]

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

    def seed_submission(self, link: str = "https://example.test/v1") -> None:
        submitted_at = self.repo.task.created_at
        self.repo.task = replace(
            self.repo.task,
            submission_version=1,
            submission_url=link,
            versioned_submission_url=link,
            submitted_at=submitted_at,
        )
        self.repo.versions = [SubmissionVersionRow(1, link, submitted_at, None)]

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

    def test_a_voice_note_without_text_is_refused(self) -> None:
        # Owner request 2026-12-11: the text is always needed; voice and screenshot are extras.
        voice: Any = object()
        with self.assertRaises(AuthenticationError) as error:
            self.service.request_changes_client(
                context("COMPANY_CLIENT", CLIENT_USER), self.id, ChangeInput("", "0:42", voice)
            )
        self.assertEqual(error.exception.code, "CHANGES_EMPTY")
        self.assertEqual(self.changes.rows, [])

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
        self.seed_submission("N/A")
        self.service.approve_client(context("COMPANY_CLIENT", CLIENT_USER), self.id, 1)
        self.assertEqual(self.repo.task.status, "APPROVED")
        kind, _, kwargs = self.events.calls[-1]
        self.assertEqual(kind, "status")
        self.assertTrue(kwargs["by_client"])
        with self.assertRaises(AuthenticationError) as error:
            self.service.approve_client(context("COMPANY_CLIENT", CLIENT_USER), self.id)
        self.assertEqual(error.exception.code, "NOT_WAITING_FOR_REVIEW")

    def test_admin_approves_over_open_changes_and_they_close(self) -> None:
        # Owner decision 2026-12-11: the Admin overrides, sent or not; the client cannot.
        self.seed_submission()
        client = context("COMPANY_CLIENT", CLIENT_USER)
        admin = context("COMPANY_ADMIN", ADMIN)
        self.service.request_changes_client(
            client, self.id, ChangeInput("Brighter", "0:10", submission_version=1)
        )
        self.assertTrue(self.repo.task.changes_open)
        with self.assertRaises(AuthenticationError) as blocked:
            self.service.approve_client(client, self.id, 1)
        self.assertEqual(blocked.exception.code, "CHANGES_OPEN")
        self.tasks.change_status_admin(
            admin,
            self.id,
            TaskStatusChangeRequest(status="APPROVED", expected_submission_version=1),
        )
        self.assertEqual(self.repo.task.status, "APPROVED")
        self.assertFalse(self.repo.task.changes_open)
        self.assertTrue(all(row.resolved_at is not None for row in self.changes.rows))
        # The approved version keeps its link.
        self.assertEqual(self.repo.task.submission_url, "https://example.test/v1")
        self.assertIsNotNone(self.repo.versions[0].approved_at)
        self.assertIn("changes still open on V1", self.repo.applied.status_change[2])  # type: ignore[union-attr]

    def test_admin_can_complete_straight_from_review_with_changes_open(self) -> None:
        self.seed_submission()
        self.service.request_changes_client(
            context("COMPANY_CLIENT", CLIENT_USER),
            self.id,
            ChangeInput("Shorter", submission_version=1),
        )
        self.tasks.change_status_admin(
            context("COMPANY_ADMIN", ADMIN),
            self.id,
            TaskStatusChangeRequest(status="COMPLETED", expected_submission_version=1),
        )
        self.assertEqual(self.repo.task.status, "COMPLETED")
        self.assertFalse(self.repo.task.changes_open)

    def test_staff_still_cannot_approve_over_open_changes(self) -> None:
        self.seed_submission()
        self.service.request_changes_client(
            context("COMPANY_CLIENT", CLIENT_USER),
            self.id,
            ChangeInput("Shorter", submission_version=1),
        )
        for who in (EMPLOYEE, MANAGER):
            role = "COMPANY_EMPLOYEE" if who == EMPLOYEE else "COMPANY_MANAGER"
            detail = self.tasks.get_worker_task(context(role, who), self.id)
            self.assertNotIn("APPROVED", detail.allowed_statuses)
            self.assertNotIn("COMPLETED", detail.allowed_statuses)

    def test_feedback_and_approval_are_bound_to_the_displayed_version(self) -> None:
        self.seed_submission()
        self.repo.task = replace(self.repo.task, draft_video_url="https://example.test/old-draft")
        client = context("COMPANY_CLIENT", CLIENT_USER)
        admin = context("COMPANY_ADMIN", ADMIN)
        self.assertTrue(self.service.client_reviews(client).items[0].can_approve)
        self.service.request_changes_client(
            client, self.id, ChangeInput("First version caption", submission_version=1)
        )
        self.assertEqual(self.changes.rows[0].submission_version, 1)
        self.assertIsNone(self.repo.task.submission_url)
        self.assertIsNone(self.repo.task.draft_video_url)
        self.assertEqual(self.repo.versions[0].url, "https://example.test/v1")
        self.assertFalse(self.service.client_reviews(client).items[0].can_approve)
        # The Admin may still approve over the open changes (owner decision 2026-12-11).
        for target in ("APPROVED", "COMPLETED"):
            self.assertIn(target, self.tasks.get_task(admin, self.id).allowed_statuses)
        with self.assertRaises(AuthenticationError) as blocked:
            self.service.approve_client(client, self.id, 1)
        self.assertEqual(blocked.exception.code, "CHANGES_OPEN")
        self.assertIn("revising", self.service.whatsapp_button(PHONE, "APPROVE", self.id, 1) or "")
        with self.assertRaises(AuthenticationError) as duplicate:
            self.tasks.change_status_admin(
                admin,
                self.id,
                TaskStatusChangeRequest(
                    status="SUBMITTED", submission_url="https://example.test/v1"
                ),
            )
        self.assertEqual(duplicate.exception.code, "SUBMISSION_LINK_ALREADY_USED")
        self.assertTrue(self.repo.task.changes_open)
        self.tasks.change_status_admin(
            admin,
            self.id,
            TaskStatusChangeRequest(status="SUBMITTED", submission_url="https://example.test/v2"),
        )
        self.assertTrue(self.service.client_reviews(client).items[0].can_approve)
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

    def test_followup_notes_keep_the_new_draft_and_resubmission_closes_the_round(self) -> None:
        self.seed_submission()
        admin = context("COMPANY_ADMIN", ADMIN)
        editor = context("COMPANY_EMPLOYEE", EMPLOYEE)
        self.service.request_changes_admin(admin, self.id, ChangeInput("First note"))
        fresh = "https://example.test/new-draft"
        with self.assertRaises(AuthenticationError) as duplicate:
            self.tasks.set_video_link(
                editor,
                self.id,
                TaskVideoLinkUpdate(
                    url="https://example.test/v1", expected_url=None, expected_submission_version=1
                ),
                admin=False,
            )
        self.assertEqual(duplicate.exception.code, "SUBMISSION_LINK_ALREADY_USED")
        self.tasks.set_video_link(
            editor,
            self.id,
            TaskVideoLinkUpdate(url=fresh, expected_url=None, expected_submission_version=1),
            admin=False,
        )
        self.service.request_changes_worker(
            context("COMPANY_MANAGER", MANAGER), self.id, ChangeInput("Another note")
        )
        self.assertIsNone(self.repo.task.submission_url)
        self.assertEqual(self.repo.task.draft_video_url, fresh)
        self.tasks.change_status_admin(
            admin, self.id, TaskStatusChangeRequest(status="IN_PROGRESS")
        )
        self.tasks.change_status_worker(
            editor, self.id, TaskStatusChangeRequest(status="SUBMITTED", submission_url=fresh)
        )
        self.assertFalse(self.repo.task.changes_open)
        self.assertIsNone(self.repo.task.draft_video_url)

    def test_approval_requires_a_valid_current_submitted_cut(self) -> None:
        admin = context("COMPANY_ADMIN", ADMIN)
        client = context("COMPANY_CLIENT", CLIENT_USER)
        for link, versioned in (
            (None, None),
            ("https://", "https://"),
            ("https://example.test/v1", "https://example.test/v2"),
        ):
            with self.subTest(link=link, versioned=versioned):
                self.seed_submission()
                self.repo.task = replace(
                    self.repo.task, submission_url=link, versioned_submission_url=versioned
                )
                self.assertFalse(self.service.client_reviews(client).items[0].can_approve)
                with self.assertRaises(AuthenticationError) as blocked:
                    self.service.approve_client(client, self.id, 1)
                self.assertEqual(blocked.exception.code, "SUBMISSION_REQUIRED")
                with self.assertRaises(AuthenticationError) as blocked:
                    self.tasks.change_status_admin(
                        admin, self.id, TaskStatusChangeRequest(status="COMPLETED")
                    )
                self.assertEqual(blocked.exception.code, "SUBMISSION_REQUIRED")
        self.repo.task = replace(self.repo.task, status="APPROVED")
        self.tasks.change_status_admin(admin, self.id, TaskStatusChangeRequest(status="COMPLETED"))
        with self.assertRaises(AuthenticationError) as blocked:
            self.tasks.change_status_admin(
                admin, self.id, TaskStatusChangeRequest(status="APPROVED")
            )
        self.assertEqual(blocked.exception.code, "SUBMISSION_REQUIRED")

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
        self.seed_submission()
        self.assertIsNone(self.service.whatsapp_button("911111111111", "APPROVE", self.id))
        reply = self.service.whatsapp_button(PHONE, "CHANGES", self.id)
        assert reply is not None
        self.assertIn(f"/reviews?task={self.id}", reply)
        self.assertEqual(self.repo.task.status, "SUBMITTED")
        reply = self.service.whatsapp_button(PHONE, "APPROVE", self.id, 1)
        assert reply is not None
        self.assertIn("approved", reply)
        self.assertEqual(self.repo.task.status, "APPROVED")

    def test_other_staff_cannot_see_a_task_they_are_not_on(self) -> None:
        with self.assertRaises(AuthenticationError):
            self.service.request_changes_worker(
                context("COMPANY_MANAGER", OTHER_MANAGER), self.id, ChangeInput("x")
            )

    # -- the team's Reviews page (owner request 2026-12-11) -----------------------------------

    def test_admin_reviews_cover_the_whole_company(self) -> None:
        self.seed_submission()
        items = self.service.team_reviews(context("COMPANY_ADMIN", ADMIN), admin=True).items
        self.assertIsNone(self.repo.review_scope)
        self.assertEqual([item.id for item in items], [self.id])
        self.assertIsNone(items[0].my_role)
        self.assertEqual(items[0].assignee.id if items[0].assignee else None, EMPLOYEE)

    def test_staff_reviews_are_only_their_own_tasks(self) -> None:
        self.seed_submission()
        mine = self.service.team_reviews(context("COMPANY_EMPLOYEE", EMPLOYEE), admin=False)
        self.assertEqual(self.repo.review_scope, EMPLOYEE)
        self.assertEqual(mine.items[0].my_role, "ASSIGNEE")
        monitored = self.service.team_reviews(context("COMPANY_MANAGER", MANAGER), admin=False)
        self.assertEqual(monitored.items[0].my_role, "MONITOR")
        other = self.service.team_reviews(context("COMPANY_MANAGER", OTHER_MANAGER), admin=False)
        self.assertEqual(other.items, [])

    def test_team_reviews_never_carry_prices(self) -> None:
        self.seed_submission()
        for who, admin in (
            (context("COMPANY_ADMIN", ADMIN), True),
            (context("COMPANY_EMPLOYEE", EMPLOYEE), False),
        ):
            dumped = self.service.team_reviews(who, admin=admin).model_dump_json()
            for hidden in ('"400.00"', '"300.00"', "client_price", "commission"):
                self.assertNotIn(hidden, dumped)

    def test_team_reviews_count_the_changes_still_to_do(self) -> None:
        self.seed_submission()
        client = context("COMPANY_CLIENT", CLIENT_USER)
        self.service.request_changes_client(
            client, self.id, ChangeInput("One", "0:10", submission_version=1)
        )
        self.service.request_changes_client(
            client, self.id, ChangeInput("Two", "0:20", submission_version=1)
        )
        item = self.service.team_reviews(context("COMPANY_ADMIN", ADMIN), admin=True).items[0]
        self.assertEqual(item.status, "REVIEW")
        self.assertTrue(item.changes_open)
        self.assertEqual(item.open_changes, 2)

    def test_team_reviews_are_refused_to_the_wrong_role(self) -> None:
        with self.assertRaises(AuthenticationError):
            self.service.team_reviews(context("COMPANY_CLIENT", CLIENT_USER), admin=False)
        with self.assertRaises(AuthenticationError):
            self.service.team_reviews(context("COMPANY_EMPLOYEE", EMPLOYEE), admin=True)
        with self.assertRaises(AuthenticationError):
            self.service.team_reviews(context("COMPANY_ADMIN", ADMIN), admin=False)


if __name__ == "__main__":
    unittest.main()
