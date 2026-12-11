"""Task workflow: creation with price snapshot, assignment, status changes, comments and files.

Rules (docs/ProductionManagementPlan.md, sections 3.2 and 4):
- Only the Company Admin creates, assigns, re-prices and approves tasks.
- An assignee moves their own task up to Submitted; a monitoring manager only changes status,
  up to Review. Approve/Complete are Admin-only.
- Workers only ever see tasks they are assigned to or monitor, without client prices or margin.
- Clients have no task access at all.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import UploadFile

from app.repositories.client_access_repository import ClientAccessRepository
from app.repositories.finance_repository import FinanceRepository
from app.repositories.package_repository import PackageRepository
from app.repositories.task_change_repository import ChangeRow, TaskChangeRepository
from app.repositories.task_repository import (
    CalendarPlanConflict,
    DuplicateSubmissionLink,
    PersonRow,
    ServiceRef,
    TaskMutation,
    TaskNotFound,
    TaskRepository,
    TaskRow,
)
from app.schemas.authentication import AuthContext
from app.schemas.calendar import CalendarPlanCreate, CalendarPlanResponse
from app.schemas.production import (
    AdminTaskDetailResponse,
    AdminTaskListResponse,
    AdminTaskResponse,
    AssigneeOptionResponse,
    AssigneeWorkloadResponse,
    BudgetCheckResponse,
    FocusAction,
    FocusTask,
    NamedRef,
    PersonRef,
    PriceChangeResponse,
    PricingPreviewResponse,
    StatusHistoryResponse,
    TaskAssets,
    TaskAssignRequest,
    TaskBlockerState,
    TaskBlockerUpdate,
    TaskChangeResponse,
    TaskCommentRequest,
    TaskCommentResponse,
    TaskCreateRequest,
    TaskDeleteCodeResponse,
    TaskFileKind,
    TaskFileResponse,
    TaskFocusResponse,
    TaskListFilters,
    TaskMonitorRequest,
    TaskPriceChangeRequest,
    TaskPriority,
    TaskStatusChangeRequest,
    TaskSubmissionVersion,
    TaskUpdateRequest,
    TaskVideoLinkUpdate,
    TaskWriteResponse,
    WorkerTaskDetailResponse,
    WorkerTaskFilters,
    WorkerTaskListResponse,
    WorkerTaskResponse,
)
from app.services.authentication_service import AuthenticationError
from app.services.media_retention import expires_at
from app.services.permission_service import validate_user_action_access
from app.services.production_rules import (
    BILLABLE_STATUSES,
    CLOSED_STATUSES,
    REVIEWABLE_STATUSES,
    TaskActorRole,
    access_allows,
    allowed_transitions,
    budget_position,
    calendar_priority,
    can_transition,
    is_billable,
    is_overdue,
    money,
    status_timestamp_updates,
    task_margin,
    valid_video_url,
)
from app.services.task_events import NoTaskEvents, TaskEvents
from app.services.task_file_storage import TaskFileStorage

logger = logging.getLogger(__name__)


def change_response(row: ChangeRow) -> TaskChangeResponse:
    voice_expiry = expires_at(row.created_at) if row.voice_path is not None else None
    return TaskChangeResponse(
        id=row.id,
        round=row.round,
        requested_by_name=row.requested_by_name,
        requested_by_role=row.requested_by_role,
        body=row.body,
        video_timestamp=row.video_timestamp,
        has_voice=bool(
            row.voice_path and voice_expiry and voice_expiry > datetime.now(timezone.utc)
        ),
        voice_expires_at=voice_expiry,
        voice_seconds=row.voice_seconds,
        voice_transcript=row.voice_transcript,
        has_image=bool(row.image_path),
        image_name=row.image_name,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
        submission_version=row.submission_version,
    )


WORKER_ROLES = {"COMPANY_MANAGER": "MANAGER", "COMPANY_EMPLOYEE": "EMPLOYEE"}
# Statuses in which the assignee is still working and may add or remove deliverables.
_WORKING_STATUSES = frozenset({"ASSIGNED", "IN_PROGRESS", "SUBMITTED", "REVIEW"})
_VIDEO_DRAFT_STATUSES = frozenset({"PENDING", "ASSIGNED", "IN_PROGRESS", "REVIEW"})
STATUS_LABELS = {
    "PENDING": "Pending",
    "ASSIGNED": "Assigned",
    "IN_PROGRESS": "In Progress",
    "SUBMITTED": "Submitted",
    "REVIEW": "Review",
    "APPROVED": "Approved",
    "COMPLETED": "Completed",
    "CANCELLED": "Cancelled",
}


def _not_found() -> AuthenticationError:
    return AuthenticationError(404, "TASK_NOT_FOUND", "Task was not found.")


NO_RATE_REASON = "No client rate yet: set the price before approving."


def _price_missing(row: TaskRow) -> bool:
    """No client price yet (owner request 2026-11-19): the task was made without a client rate
    and nobody has entered a price. A deliberate 0 (with its own reason) or a monthly package is
    a real price."""
    if row.package_id is not None:
        return False
    return Decimal(row.client_price_final or 0) <= 0 and row.client_price_reason in (
        "",
        NO_RATE_REASON,
    )


def _require_price(row: TaskRow) -> None:
    if _price_missing(row):
        raise AuthenticationError(
            409,
            "CLIENT_PRICE_REQUIRED",
            "Set the client price for this task first: this client has no rate for the service. "
            "Use Edit price on the task, or set the client's rate in Services & Pricing.",
        )


def can_approve_submission(
    row: TaskRow, *, allow_completed: bool = False, admin_override: bool = False
) -> bool:
    """`admin_override` (owner decision 2026-12-11): the Admin may approve the latest version
    even while changes asked on it are still open; asking for changes cleared its link, so the
    version's own link is checked instead."""
    override = admin_override and row.changes_open
    link = row.versioned_submission_url if override else row.submission_url
    return (
        (row.status in REVIEWABLE_STATUSES or (allow_completed and row.status == "COMPLETED"))
        and (override or not row.changes_open)
        and row.assignee_user_id is not None
        and not _price_missing(row)
        and row.submitted_at is not None
        and row.submission_version > 0
        and link is not None
        and link == row.versioned_submission_url
        and (link == "N/A" or valid_video_url(link))
    )


_WorkerShape = TypeVar("_WorkerShape", bound=WorkerTaskResponse)


def _view_only(task: _WorkerShape, context: AuthContext) -> _WorkerShape:
    """Access Control "Tasks: View" (owner request 2026-12-03): no moves, uploads or comments.
    The server refuses those writes anyway; this only keeps the buttons away."""
    from app.services.access_control_service import access_control_service

    try:
        level = access_control_service.values(context).get("feature.tasks")
    except Exception:  # noqa: BLE001 - the write check still applies
        return task
    # "NONE" too: such a person can still open a review from the Reviews page (2026-12-11),
    # but only to look.
    if level in ("VIEW", "NONE"):
        task.allowed_statuses = []
        task.can_upload_deliverables = False
        task.can_comment = False
        if isinstance(task, WorkerTaskDetailResponse):
            task.can_request_changes = False
            task.can_edit_video_link = False
    return task


class TaskService:
    def __init__(
        self,
        repository: TaskRepository | None = None,
        finance_repository: FinanceRepository | None = None,
        storage: TaskFileStorage | None = None,
        events: TaskEvents | None = None,
        packages: PackageRepository | None = None,
        access: ClientAccessRepository | None = None,
        changes: TaskChangeRepository | None = None,
    ):
        self.repository = repository or TaskRepository()
        self.changes = changes or TaskChangeRepository()
        self.finance = finance_repository or FinanceRepository()
        self.packages = packages or PackageRepository()
        self.access = access or ClientAccessRepository()
        self.storage = storage or TaskFileStorage()
        # Notifications are sent only by the app's own instance (see the bottom of this file).
        self.events = events or NoTaskEvents()

    # -- access ----------------------------------------------------------------------------

    @staticmethod
    def _admin(context: AuthContext, action: str) -> UUID:
        if context.role != "COMPANY_ADMIN" or context.company_id is None:
            raise AuthenticationError(
                403, "COMPANY_ADMIN_REQUIRED", "Only the Company Admin can manage tasks."
            )
        if not validate_user_action_access(str(context.user_id), context.role, "TASKS", action):
            raise AuthenticationError(
                403, f"TASKS_{action}_REQUIRED", f"Tasks {action.lower()} permission is required."
            )
        return context.company_id

    @staticmethod
    def _worker(context: AuthContext) -> tuple[UUID, str]:
        role = WORKER_ROLES.get(context.role)
        if role is None or context.company_id is None:
            raise AuthenticationError(
                403, "TEAM_MEMBER_REQUIRED", "Only managers and employees have a task workspace."
            )
        if not validate_user_action_access(str(context.user_id), context.role, "TASKS", "VIEW"):
            raise AuthenticationError(
                403, "TASKS_VIEW_REQUIRED", "Tasks view permission is required."
            )
        return context.company_id, role

    def _today(self, company_id: UUID) -> date:
        try:
            zone = ZoneInfo(self.finance.company_timezone(company_id))
        except Exception:
            zone = ZoneInfo("UTC")
        return datetime.now(zone).date()

    def _load(self, company_id: UUID, task_id: UUID) -> TaskRow:
        row = self.repository.get_task(company_id, task_id)
        if row is None:
            raise _not_found()
        return row

    @staticmethod
    def _worker_role(
        row: TaskRow, user_id: UUID, levels: dict[UUID, str] | None = None
    ) -> TaskActorRole | None:
        """The person's part in a task: their own work, monitoring, or access to its client
        (owner request 2026-11-26: Write moves status like a monitor, Read only looks)."""
        if row.assignee_user_id == user_id:
            return "ASSIGNEE"
        if row.monitor_user_id == user_id:
            return "MONITOR"
        level = (levels or {}).get(row.client_id)
        if access_allows(level, "WRITE"):
            return "CLIENT_WRITE"
        if level is not None:
            return "CLIENT_READ"
        return None

    def _levels(self, company_id: UUID, user_id: UUID) -> dict[UUID, str]:
        return self.access.levels_for_user(company_id, user_id)

    def _load_for_worker(
        self, company_id: UUID, user_id: UUID, task_id: UUID
    ) -> tuple[TaskRow, TaskActorRole]:
        row = self.repository.get_task(company_id, task_id)
        role = self._worker_role(row, user_id, self._levels(company_id, user_id)) if row else None
        if row is None or role is None:
            # Same answer for "missing" and "not yours", so task ids cannot be probed.
            raise _not_found()
        return row, role

    def _require_person(self, company_id: UUID, user_id: UUID, code: str, label: str) -> PersonRow:
        person = self.repository.get_person(company_id, user_id)
        if person is None:
            raise AuthenticationError(
                404, code, f"{label} was not found or is not an active manager or employee."
            )
        return person

    def _require_assignee(self, company_id: UUID, user_id: UUID) -> PersonRow:
        person = self.repository.get_assignee(company_id, user_id)
        if person is None:
            raise AuthenticationError(
                404,
                "ASSIGNEE_NOT_FOUND",
                "Assignee was not found or is not an active manager, employee or admin.",
            )
        return person

    def _require_monitor(
        self, company_id: UUID, monitor_id: UUID, assignee_id: UUID | None
    ) -> PersonRow:
        monitor = self._require_person(company_id, monitor_id, "MONITOR_NOT_FOUND", "Monitor")
        if monitor.role != "MANAGER":
            raise AuthenticationError(
                422, "MONITOR_MUST_BE_MANAGER", "Only a manager can be set as a task monitor."
            )
        if assignee_id is not None and monitor_id == assignee_id:
            raise AuthenticationError(
                422,
                "MONITOR_IS_ASSIGNEE",
                "The monitor must be a different person from the assignee.",
            )
        return monitor

    # -- response builders -----------------------------------------------------------------

    @staticmethod
    def _blocker(row: TaskRow) -> TaskBlockerState | None:
        if not row.blocked_reason or not row.blocked_by or row.blocked_at is None:
            return None
        return TaskBlockerState.model_validate(
            {
                "reason": row.blocked_reason,
                "waiting_on": row.blocked_by,
                "since": (
                    row.blocked_at
                    if row.blocked_at.tzinfo
                    else row.blocked_at.replace(tzinfo=timezone.utc)
                ),
            }
        )

    def _admin_task(self, row: TaskRow, today: date) -> AdminTaskResponse:
        has_assignee = row.assignee_user_id is not None
        return AdminTaskResponse(
            id=row.id,
            code=row.code,
            title=row.title,
            submission_url=row.submission_url,
            submission_version=row.submission_version,
            description=row.description,
            priority=row.priority,
            status=row.status,
            client=NamedRef(id=row.client_id, name=row.client_name, code=row.client_code),
            service=NamedRef(id=row.service_id, name=row.service_name, code=row.service_code),
            assignee=(
                PersonRef(
                    id=row.assignee_user_id,
                    name=row.assignee_name or "",
                    role=row.assignee_type,
                    image_url=row.assignee_image_url,
                )
                if row.assignee_user_id is not None
                else None
            ),
            monitor=(
                NamedRef(id=row.monitor_user_id, name=row.monitor_name or "")
                if row.monitor_user_id is not None
                else None
            ),
            due_date=row.due_date,
            estimate_minutes=row.estimate_minutes,
            blocker=self._blocker(row),
            is_overdue=is_overdue(row.status, row.due_date, today),
            billable=is_billable(row.status),
            currency=row.currency,
            client_pricing_model=row.client_pricing_model,
            client_price_default=row.client_price_default,
            client_price=money(row.client_price_final),
            client_price_reason=row.client_price_reason,
            commission_default=row.commission_default,
            commission=row.commission_final,
            commission_reason=row.commission_reason,
            margin=task_margin(row.client_price_final, row.commission_final),
            allowed_statuses=allowed_transitions(
                "ADMIN",
                row.status,
                has_assignee,
                row.changes_open,
                current_submission=can_approve_submission(
                    row, allow_completed=True, admin_override=True
                ),
            ),
            files_count=row.files_count,
            comments_count=row.comments_count,
            created_by_name=row.created_by_name,
            created_at=row.created_at,
            updated_at=row.updated_at,
            assigned_at=row.assigned_at,
            started_at=row.started_at,
            submitted_at=row.submitted_at,
            approved_at=row.approved_at,
            completed_at=row.completed_at,
            cancelled_at=row.cancelled_at,
            change_round=row.change_round,
            changes_open=row.changes_open,
        )

    def _shared_detail(
        self, task_id: UUID
    ) -> tuple[list[StatusHistoryResponse], list[TaskCommentResponse], list[TaskFileResponse]]:
        history = [
            StatusHistoryResponse(
                id=item.id,
                from_status=item.from_status,
                to_status=item.to_status,
                note=item.note,
                actor_name=item.actor_name,
                created_at=item.created_at,
            )
            for item in self.repository.list_history(task_id)
        ]
        comments = [
            TaskCommentResponse(**item.__dict__) for item in self.repository.list_comments(task_id)
        ]
        files = [
            TaskFileResponse(
                id=item.id,
                kind=item.kind,
                file_name=item.file_name,
                mime_type=item.mime_type,
                size_bytes=item.size_bytes,
                uploaded_by_name=item.uploaded_by_name,
                created_at=item.created_at,
            )
            for item in self.repository.list_files(task_id)
        ]
        return history, comments, files

    def _admin_detail(self, company_id: UUID, task_id: UUID) -> AdminTaskDetailResponse:
        row = self._load(company_id, task_id)
        history, comments, files = self._shared_detail(task_id)
        price_changes = [
            PriceChangeResponse(
                id=item.id,
                field=item.field,
                old_amount=item.old_amount,
                new_amount=item.new_amount,
                reason=item.reason,
                actor_name=item.actor_name,
                created_at=item.created_at,
            )
            for item in self.repository.list_price_changes(task_id)
        ]
        return AdminTaskDetailResponse(
            **self._admin_task(row, self._today(company_id)).model_dump(),
            status_history=history,
            price_changes=price_changes,
            comments=comments,
            files=files,
            deletable=row.status not in BILLABLE_STATUSES
            and self.repository.task_source(company_id, task_id) == "TASKS_PAGE",
            assets=self._assets(company_id, task_id),
            changes=self._change_responses(task_id),
            submission_versions=self._submission_versions(company_id, row),
            can_request_changes=row.status in ("SUBMITTED", "REVIEW"),
            draft_video_url=row.draft_video_url,
            can_edit_video_link=row.status in _VIDEO_DRAFT_STATUSES,
        )

    def _assets(self, company_id: UUID, task_id: UUID) -> TaskAssets | None:
        found = self.repository.task_assets(company_id, task_id)
        if found is None:
            return None
        return TaskAssets(
            entry_id=found.entry_id,
            reference_url=found.reference_url,
            script_url=found.script_url,
            video_url=found.video_url,
            pdf_url=found.pdf_url,
            notes=found.notes,
            script_file_name=found.script_file_name,
            recorded=found.recorded,
            from_client=found.from_client,
            caption=found.caption,
            thumbnail_url=found.thumbnail_url,
            instagram_post_url=found.instagram_post_url,
            youtube_post_url=found.youtube_post_url,
        )

    def _require_recorded(self, company_id: UUID, task_id: UUID) -> None:
        """A video the client asked for in their calendar is assigned only once the client has
        ticked Recorded (owner request 2026-12-03)."""
        found = self.repository.task_assets(company_id, task_id)
        if found is not None and found.from_client and not found.recorded:
            raise AuthenticationError(
                409,
                "NOT_RECORDED_YET",
                "The client has not recorded this video yet. Assign it once they tick "
                "Recorded in their content calendar.",
            )

    def _worker_task(
        self, row: TaskRow, user_id: UUID, today: date, levels: dict[UUID, str] | None = None
    ) -> WorkerTaskResponse:
        role = self._worker_role(row, user_id, levels)
        if role is None:
            raise _not_found()
        own_manager_task = role == "ASSIGNEE" and row.assignee_type == "MANAGER"
        works_on_it = role in ("ASSIGNEE", "CLIENT_WRITE")
        return WorkerTaskResponse(
            id=row.id,
            code=row.code,
            title=row.title,
            submission_url=row.submission_url,
            submission_version=row.submission_version,
            description=row.description,
            priority=row.priority,
            status=row.status,
            client_name=row.client_name,
            service_name=row.service_name,
            my_role=role,
            assignee_name=row.assignee_name if role != "ASSIGNEE" else None,
            assignee_image_url=row.assignee_image_url,
            due_date=row.due_date,
            blocker=self._blocker(row),
            is_overdue=is_overdue(row.status, row.due_date, today),
            my_commission=row.commission_final if own_manager_task else None,
            currency=row.currency,
            allowed_statuses=allowed_transitions(role, row.status, True, row.changes_open),
            can_upload_deliverables=works_on_it and row.status in _WORKING_STATUSES,
            can_comment=role != "CLIENT_READ",
            files_count=row.files_count,
            comments_count=row.comments_count,
            created_at=row.created_at,
            assigned_at=row.assigned_at,
            submitted_at=row.submitted_at,
            approved_at=row.approved_at,
            completed_at=row.completed_at,
            change_round=row.change_round,
            changes_open=row.changes_open,
        )

    def _worker_detail(
        self, company_id: UUID, user_id: UUID, task_id: UUID
    ) -> WorkerTaskDetailResponse:
        row, role = self._load_for_worker(company_id, user_id, task_id)
        history, comments, files = self._shared_detail(task_id)
        levels = self._levels(company_id, user_id)
        return WorkerTaskDetailResponse(
            **self._worker_task(row, user_id, self._today(company_id), levels).model_dump(),
            client_id=row.client_id,
            status_history=history,
            comments=comments,
            files=files,
            assets=self._assets(company_id, task_id),
            changes=self._change_responses(task_id),
            submission_versions=self._submission_versions(company_id, row),
            # The task's manager (or someone with write access) checks work too (2026-12-08).
            can_request_changes=role in ("MONITOR", "CLIENT_WRITE")
            and row.status in ("SUBMITTED", "REVIEW"),
            draft_video_url=row.draft_video_url if role == "ASSIGNEE" else None,
            can_edit_video_link=role == "ASSIGNEE" and row.status in _VIDEO_DRAFT_STATUSES,
        )

    def budget_check(
        self,
        company_id: UUID,
        client_id: UUID,
        client_name: str,
        currency: str,
        task_amount: Decimal | None,
        exclude_task_id: UUID | None = None,
    ) -> BudgetCheckResponse:
        totals = self.repository.budget_totals(company_id, client_id, exclude_task_id)
        position = budget_position(totals.total, totals.used, totals.committed, task_amount)
        if not position.has_budget:
            message = f"No payment from {client_name} yet, so there is no budget to check."
        elif position.exceeds_with_new_task:
            message = (
                f"This task takes {client_name} over budget by "
                f"{currency} {position.projected_overage:,.2f}."
            )
        elif task_amount is not None:
            left = position.total - position.projected_used
            message = f"{currency} {left:,.2f} of {client_name}'s budget is left after this task."
        else:
            message = f"{currency} {position.remaining:,.2f} of {client_name}'s budget is left."
        return BudgetCheckResponse(
            has_budget=position.has_budget,
            currency=currency,
            total=position.total,
            used=position.used,
            committed=position.committed,
            remaining=position.remaining,
            overage=position.overage,
            projected_used=position.projected_used,
            projected_overage=position.projected_overage,
            exceeds_with_new_task=position.exceeds_with_new_task,
            message=message,
        )

    def _write_response(self, company_id: UUID, task_id: UUID) -> TaskWriteResponse:
        detail = self._admin_detail(company_id, task_id)
        amount = None if detail.status == "CANCELLED" else detail.client_price
        budget = self.budget_check(
            company_id, detail.client.id, detail.client.name, detail.currency, amount, task_id
        )
        return TaskWriteResponse(task=detail, budget=budget)

    # -- admin: reads ----------------------------------------------------------------------

    def list_tasks(self, context: AuthContext, filters: TaskListFilters) -> AdminTaskListResponse:
        company_id = self._admin(context, "VIEW")
        today = self._today(company_id)
        rows, total = self.repository.list_tasks(company_id, filters, today)
        return AdminTaskListResponse(
            items=[self._admin_task(row, today) for row in rows],
            page=filters.page,
            page_size=filters.page_size,
            total=total,
            total_pages=max(1, (total + filters.page_size - 1) // filters.page_size),
        )

    def get_task(self, context: AuthContext, task_id: UUID) -> AdminTaskDetailResponse:
        task = self._admin_detail(self._admin(context, "VIEW"), task_id)
        task.can_edit_video_link = task.can_edit_video_link and validate_user_action_access(
            str(context.user_id), context.role, "TASKS", "EDIT"
        )
        return task

    def set_video_link(
        self, context: AuthContext, task_id: UUID, request: TaskVideoLinkUpdate, *, admin: bool
    ) -> None:
        company_id = self._admin(context, "EDIT") if admin else self._worker(context)[0]
        if not admin and not validate_user_action_access(
            str(context.user_id), context.role, "TASKS", "EDIT"
        ):
            raise AuthenticationError(
                403, "TASKS_EDIT_REQUIRED", "Tasks edit permission is required."
            )

        def plan(row: TaskRow) -> TaskMutation:
            if not admin and row.assignee_user_id != context.user_id:
                raise _not_found()
            if row.status not in _VIDEO_DRAFT_STATUSES:
                raise AuthenticationError(
                    409, "VIDEO_LINK_LOCKED", "This task is already submitted or closed."
                )
            if request.expected_submission_version != row.submission_version or (
                request.expected_url != row.draft_video_url and request.url != row.draft_video_url
            ):
                raise AuthenticationError(
                    409,
                    "VIDEO_LINK_CHANGED",
                    "The video link changed. Refresh this task and retry.",
                )
            if request.url == row.draft_video_url:
                return TaskMutation()
            return TaskMutation(updates={"draft_video_url": request.url})

        self._mutate(company_id, task_id, context.user_id, plan)

    def assignee_options(self, context: AuthContext) -> list[AssigneeOptionResponse]:
        company_id = self._admin(context, "VIEW")
        return [
            AssigneeOptionResponse(
                id=person.id,
                name=person.name,
                role=person.role,
                code=person.code,
                email=person.email,
            )
            for person in self.repository.list_assignees(company_id)
        ]

    def assignee_workload(
        self,
        context: AuthContext,
        user_id: UUID,
        due_date: date,
        exclude_task_id: UUID | None,
    ) -> AssigneeWorkloadResponse:
        company_id = self._admin(context, "VIEW")
        self._require_assignee(company_id, user_id)
        start = due_date - timedelta(days=due_date.weekday())
        end = start + timedelta(days=6)
        workload = self.repository.assignee_workload(company_id, user_id, end, exclude_task_id)
        if workload is None:
            raise AuthenticationError(404, "ASSIGNEE_NOT_FOUND", "This person was not found.")
        capacity, assigned, count = workload
        return AssigneeWorkloadResponse(
            start=start,
            end=end,
            assigned_minutes=assigned,
            capacity_minutes=capacity,
            task_count=count,
        )

    def set_assignee_capacity(self, context: AuthContext, user_id: UUID, capacity: int) -> None:
        company_id = self._admin(context, "ASSIGN")
        self._require_assignee(company_id, user_id)
        if not self.repository.set_assignee_capacity(company_id, user_id, capacity):
            raise AuthenticationError(404, "ASSIGNEE_NOT_FOUND", "This person was not found.")
        self.events.changed(company_id)

    def set_blocker(
        self,
        context: AuthContext,
        task_id: UUID,
        request: TaskBlockerUpdate,
        *,
        admin: bool,
    ) -> None:
        from app.services import realtime

        if admin:
            company_id = self._admin(context, "EDIT")
            levels: dict[UUID, str] = {}
        else:
            company_id, _ = self._worker(context)
            if not validate_user_action_access(str(context.user_id), context.role, "TASKS", "EDIT"):
                raise AuthenticationError(
                    403, "TASKS_EDIT_REQUIRED", "Tasks edit permission is required."
                )
            levels = self._levels(company_id, context.user_id)
        audience = {context.user_id}

        def plan(row: TaskRow) -> TaskMutation:
            if not admin:
                role = self._worker_role(row, context.user_id, levels)
                if role is None:
                    raise _not_found()
                if role == "CLIENT_READ":
                    raise AuthenticationError(403, "TASK_READ_ONLY", "This task is view only.")
            if row.status in CLOSED_STATUSES:
                raise AuthenticationError(409, "TASK_CLOSED", "This task is closed.")
            for person in (row.assignee_user_id, row.monitor_user_id):
                if person is not None:
                    audience.add(person)
            reason = request.reason or None
            if row.blocked_reason == reason and row.blocked_by == request.waiting_on:
                return TaskMutation()
            return TaskMutation(
                updates={
                    "blocked_reason": reason,
                    "blocked_by": request.waiting_on,
                    "blocked_at": (
                        (row.blocked_at or datetime.now(timezone.utc)) if reason else None
                    ),
                }
            )

        self._mutate(company_id, task_id, context.user_id, plan)
        realtime.publish(audience, "task.changed", {"task_id": str(task_id)})

    def pricing_preview(
        self,
        context: AuthContext,
        client_id: UUID,
        service_id: UUID,
        assignee_user_id: UUID | None,
        client_price: Decimal | None,
    ) -> PricingPreviewResponse:
        """Default rates and budget impact, so the Admin sees them before saving a task."""
        company_id = self._admin(context, "VIEW")
        client = self.repository.get_client(company_id, client_id)
        if client is None:
            raise AuthenticationError(404, "CLIENT_NOT_FOUND", "Client was not found.")
        service = self.repository.get_service(company_id, service_id)
        if service is None:
            raise AuthenticationError(404, "SERVICE_NOT_FOUND", "Service was not found.")
        default_price = self.repository.current_rate(company_id, "CLIENT", client_id, service_id)
        person = None
        commission_default = None
        if assignee_user_id is not None:
            person = self._require_assignee(company_id, assignee_user_id)
            if person.role == "MANAGER":
                commission_default = self.repository.current_rate(
                    company_id, "MANAGER", person.id, service_id
                )
        currency = self.repository.company_currency(company_id)
        amount = client_price if client_price is not None else default_price
        return PricingPreviewResponse(
            client=NamedRef(id=client.id, name=client.name, code=client.code),
            service=NamedRef(id=service.id, name=service.name, code=service.code),
            client_pricing_model=service.client_pricing_model,
            client_price_default=default_price,
            assignee=(
                PersonRef(id=person.id, name=person.name, role=person.role) if person else None
            ),
            commission_default=commission_default,
            currency=currency,
            budget=self.budget_check(company_id, client.id, client.name, currency, amount),
        )

    # -- admin: writes ---------------------------------------------------------------------

    def _commission_for(
        self,
        company_id: UUID,
        person: PersonRow,
        service_id: UUID,
        requested: Decimal | None,
    ) -> tuple[Decimal | None, Decimal | None]:
        """(default, final) commission for an assignee. Employees are salaried and the Admin's
        own tasks earn nothing: only managers get commission."""
        if person.role != "MANAGER":
            if requested is not None:
                raise AuthenticationError(
                    422,
                    "COMMISSION_NOT_ALLOWED",
                    (
                        "Employees are paid a monthly salary, so tasks assigned to them have no commission."
                        if person.role == "EMPLOYEE"
                        else "Tasks the Admin does have no commission."
                    ),
                )
            return None, None
        default = self.repository.current_rate(company_id, "MANAGER", person.id, service_id)
        final = requested if requested is not None else default
        if final is None:
            raise AuthenticationError(
                422,
                "COMMISSION_REQUIRED",
                f"No commission rate is set for {person.name} on this service. "
                "Enter the commission for this task.",
            )
        return default, money(final)

    def create_task(self, context: AuthContext, request: TaskCreateRequest) -> TaskWriteResponse:
        company_id = self._admin(context, "CREATE")
        if request.due_date is None:
            raise AuthenticationError(
                422, "DUE_DATE_REQUIRED", "Choose the due date for this task."
            )
        client = self.repository.get_client(company_id, request.client_id)
        if client is None:
            raise AuthenticationError(404, "CLIENT_NOT_FOUND", "Client was not found.")
        if client.status != "ACTIVE":
            raise AuthenticationError(
                409, "CLIENT_INACTIVE", "Tasks cannot be created for an inactive client."
            )
        service = self.repository.get_service(company_id, request.service_id)
        if service is None:
            raise AuthenticationError(404, "SERVICE_NOT_FOUND", "Service was not found.")
        if service.status != "ACTIVE":
            raise AuthenticationError(
                409, "SERVICE_INACTIVE", "Tasks cannot use an inactive service."
            )

        default_price = self.repository.current_rate(company_id, "CLIENT", client.id, service.id)
        final_price = request.client_price if request.client_price is not None else default_price
        if final_price is None:
            raise AuthenticationError(
                422,
                "CLIENT_PRICE_REQUIRED",
                f"No rate is set for {client.name} on {service.name}. Enter the price for this task.",
            )
        final_price = money(final_price)
        price_changes: list[tuple[str, Decimal | None, Decimal | None, str]] = []
        if default_price is None or money(default_price) != final_price:
            price_changes.append(
                ("CLIENT_PRICE", default_price, final_price, request.client_price_reason)
            )

        person = None
        commission_default = commission_final = None
        if request.assignee_user_id is not None:
            person = self._require_assignee(company_id, request.assignee_user_id)
            commission_default, commission_final = self._commission_for(
                company_id, person, service.id, request.commission
            )
            if commission_final is not None and (
                commission_default is None or money(commission_default) != commission_final
            ):
                price_changes.append(
                    ("COMMISSION", commission_default, commission_final, request.commission_reason)
                )
        elif request.commission is not None:
            raise AuthenticationError(
                422, "ASSIGNEE_REQUIRED", "Choose a manager before entering a commission."
            )
        if request.monitor_user_id is not None:
            self._require_monitor(company_id, request.monitor_user_id, request.assignee_user_id)

        status = "ASSIGNED" if person else "PENDING"
        task_id = self.repository.create_task(
            company_id,
            context.user_id,
            {
                "client_id": client.id,
                "service_id": service.id,
                "title": request.title,
                "description": request.description,
                "recorded": request.recorded,
                "calendar_entry_id": request.calendar_entry_id,
                "reference_url": request.reference_url,
                "video_url": request.video_url,
                "pdf_url": request.pdf_url,
                "priority": request.priority,
                "status": status,
                "assignee_user_id": person.id if person else None,
                "assignee_type": person.role if person else None,
                "monitor_user_id": request.monitor_user_id,
                "due_date": request.due_date,
                "estimate_minutes": request.estimate_minutes,
                "client_pricing_model": service.client_pricing_model,
                "client_price_default": default_price,
                "client_price_final": final_price,
                "client_price_reason": request.client_price_reason,
                "commission_default": commission_default,
                "commission_final": commission_final,
                "commission_reason": request.commission_reason if person else "",
                "assigned_at": datetime.now(timezone.utc) if person else None,
            },
            price_changes,
        )
        self.events.assigned(company_id, task_id, context.user_id, None, None)
        self.events.changed(company_id)
        return self._write_response(company_id, task_id)

    def update_task(
        self, context: AuthContext, task_id: UUID, request: TaskUpdateRequest
    ) -> AdminTaskDetailResponse:
        company_id = self._admin(context, "EDIT")
        updates = request.model_dump(include=request.model_fields_set)

        def plan(_: TaskRow) -> TaskMutation:
            return TaskMutation(updates=updates)

        self._mutate(company_id, task_id, context.user_id, plan)
        return self._admin_detail(company_id, task_id)

    def assign_task(
        self, context: AuthContext, task_id: UUID, request: TaskAssignRequest
    ) -> TaskWriteResponse:
        company_id = self._admin(context, "ASSIGN")
        person = self._require_assignee(company_id, request.assignee_user_id)
        if request.monitor_user_id is not None:
            self._require_monitor(company_id, request.monitor_user_id, person.id)
        current = self._load(company_id, task_id)
        if current.assignee_user_id is None:
            self._require_recorded(company_id, task_id)
        commission_default, commission_final = self._commission_for(
            company_id, person, current.service_id, request.commission
        )

        def plan(row: TaskRow) -> TaskMutation:
            if row.status in CLOSED_STATUSES:
                raise AuthenticationError(
                    409,
                    "TASK_CLOSED",
                    "Approved, completed or cancelled tasks cannot be reassigned.",
                )
            _require_price(row)
            mutation = TaskMutation(
                updates={
                    "assignee_user_id": person.id,
                    "assignee_type": person.role,
                    "monitor_user_id": request.monitor_user_id,
                    "commission_default": commission_default,
                    "commission_final": commission_final,
                    "commission_reason": (
                        request.commission_reason if commission_final is not None else ""
                    ),
                }
            )
            now = datetime.now(timezone.utc)
            if row.status == "PENDING":
                mutation.updates["status"] = "ASSIGNED"
                mutation.updates.update(
                    status_timestamp_updates(
                        "ASSIGNED",
                        now,
                        assigned_at=row.assigned_at,
                        started_at=row.started_at,
                        approved_at=row.approved_at,
                    )
                )
                mutation.status_change = ("PENDING", "ASSIGNED", f"Assigned to {person.name}")
            elif row.assignee_user_id != person.id:
                mutation.status_change = (
                    row.status,
                    row.status,
                    f"Reassigned from {row.assignee_name or 'nobody'} to {person.name}",
                )
            old = row.commission_final
            changed = (old is None) != (commission_final is None) or (
                old is not None and commission_final is not None and money(old) != commission_final
            )
            first_assignment = row.assignee_user_id is None
            if first_assignment and commission_final is not None:
                if commission_default is None or money(commission_default) != commission_final:
                    mutation.price_changes.append(
                        (
                            "COMMISSION",
                            commission_default,
                            commission_final,
                            request.commission_reason,
                        )
                    )
            elif not first_assignment and changed:
                reason = request.commission_reason or f"Reassigned to {person.name}"
                mutation.price_changes.append(("COMMISSION", old, commission_final, reason))
            return mutation

        self._mutate(company_id, task_id, context.user_id, plan)
        self.events.assigned(
            company_id, task_id, context.user_id, current.assignee_user_id, current.monitor_user_id
        )
        return self._write_response(company_id, task_id)

    def set_monitor(
        self, context: AuthContext, task_id: UUID, request: TaskMonitorRequest
    ) -> AdminTaskDetailResponse:
        company_id = self._admin(context, "ASSIGN")
        current = self._load(company_id, task_id)
        if request.monitor_user_id is not None:
            self._require_monitor(company_id, request.monitor_user_id, current.assignee_user_id)

        def plan(row: TaskRow) -> TaskMutation:
            if (
                request.monitor_user_id is not None
                and request.monitor_user_id == row.assignee_user_id
            ):
                raise AuthenticationError(
                    422,
                    "MONITOR_IS_ASSIGNEE",
                    "The monitor must be a different person from the assignee.",
                )
            return TaskMutation(updates={"monitor_user_id": request.monitor_user_id})

        self._mutate(company_id, task_id, context.user_id, plan)
        self.events.assigned(
            company_id, task_id, context.user_id, current.assignee_user_id, current.monitor_user_id
        )
        return self._admin_detail(company_id, task_id)

    def change_prices(
        self, context: AuthContext, task_id: UUID, request: TaskPriceChangeRequest
    ) -> TaskWriteResponse:
        company_id = self._admin(context, "EDIT")

        def plan(row: TaskRow) -> TaskMutation:
            mutation = TaskMutation()
            if request.client_price is not None:
                new_price = money(request.client_price)
                if new_price != money(row.client_price_final):
                    mutation.updates["client_price_final"] = new_price
                    mutation.updates["client_price_reason"] = request.client_price_reason
                    mutation.price_changes.append(
                        (
                            "CLIENT_PRICE",
                            row.client_price_final,
                            new_price,
                            request.client_price_reason,
                        )
                    )
            if request.commission is not None:
                if row.assignee_type != "MANAGER":
                    raise AuthenticationError(
                        422,
                        "COMMISSION_NOT_ALLOWED",
                        "Only tasks assigned to a manager have a commission.",
                    )
                new_commission = money(request.commission)
                if row.commission_final is None or new_commission != money(row.commission_final):
                    mutation.updates["commission_final"] = new_commission
                    mutation.updates["commission_reason"] = request.commission_reason
                    mutation.price_changes.append(
                        (
                            "COMMISSION",
                            row.commission_final,
                            new_commission,
                            request.commission_reason,
                        )
                    )
            return mutation

        self._mutate(company_id, task_id, context.user_id, plan)
        return self._write_response(company_id, task_id)

    def change_status_admin(
        self, context: AuthContext, task_id: UUID, request: TaskStatusChangeRequest
    ) -> TaskWriteResponse:
        action = "APPROVE" if request.status in BILLABLE_STATUSES else "EDIT"
        company_id = self._admin(context, action)
        previous: dict[str, str] = {}

        def plan(row: TaskRow) -> TaskMutation:
            previous["status"] = row.status
            mutation = self._status_plan(row, "ADMIN", request)
            if request.status in BILLABLE_STATUSES and row.status not in BILLABLE_STATUSES:
                self._cover_by_package(company_id, row, mutation)
            return mutation

        self._mutate(company_id, task_id, context.user_id, plan)
        self.events.status_changed(
            company_id, task_id, context.user_id, previous.get("status"), by_admin=True
        )
        return self._write_response(company_id, task_id)

    def _cover_by_package(self, company_id: UUID, row: TaskRow, mutation: TaskMutation) -> None:
        """Monthly packages (owner request 2026-11-15): while the client's package for this
        month still has videos left, an approved video is covered by it (price 0, recorded as a
        price change with the reason). Extra videos keep their per-item price."""
        if row.package_id is not None:
            return
        today = self._today(company_id)
        package = self.packages.active_on(company_id, row.client_id, today)
        if package is None:
            return
        month_start = today.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        used = self.packages.covered_in_month(
            package.id, self.finance.company_timezone(company_id), month_start, month_end
        )
        if used >= package.videos_included:
            return
        reason = (
            f"Included in {package.name} ({used + 1} of {package.videos_included}, "
            f"{month_start:%b %Y})"
        )
        mutation.updates.update(
            {
                "package_id": package.id,
                "client_price_final": money(0),
                "client_price_reason": reason,
            }
        )
        mutation.price_changes.append(("CLIENT_PRICE", row.client_price_final, money(0), reason))

    def _status_plan(
        self, row: TaskRow, role: TaskActorRole, request: TaskStatusChangeRequest
    ) -> TaskMutation:
        target = request.status
        if (
            request.expected_submission_version is not None
            and request.expected_submission_version != row.submission_version
        ):
            raise AuthenticationError(
                409,
                "SUBMISSION_CHANGED",
                "A newer version is available. Refresh and review it first.",
            )
        if target == row.status:
            raise AuthenticationError(409, "STATUS_UNCHANGED", "The task already has this status.")
        approving = role == "ADMIN" and target in BILLABLE_STATUSES
        # The Admin may approve over open changes (owner decision 2026-12-11): the latest version
        # is approved as it is and the open changes close with it. The client cannot (checked in
        # the review service before it gets here).
        overriding = approving and row.changes_open
        if target != "CANCELLED":
            _require_price(row)
        has_assignee = row.assignee_user_id is not None
        if not can_transition(role, row.status, target, has_assignee, row.changes_open):
            if role == "ADMIN" and not has_assignee:
                detail = "Assign someone to this task before moving it forward."
            elif role == "ADMIN":
                detail = "A task with an assignee cannot go back to Pending."
            elif target in BILLABLE_STATUSES or target == "CANCELLED":
                detail = "Only the Admin can approve, complete or cancel tasks."
            else:
                detail = (
                    f"You cannot move this task from {STATUS_LABELS[row.status]} "
                    f"to {STATUS_LABELS[target]}."
                )
            raise AuthenticationError(409, "INVALID_STATUS_CHANGE", detail)
        if (
            approving
            and (row.status, target) != ("APPROVED", "COMPLETED")
            and not can_approve_submission(row, allow_completed=True, admin_override=True)
        ):
            raise AuthenticationError(
                409,
                "SUBMISSION_REQUIRED",
                "Submit the latest video with its link or choose N/A before approving it.",
            )
        updates: dict[str, object] = {"status": target}
        updates.update(
            status_timestamp_updates(
                target,
                datetime.now(timezone.utc),
                assigned_at=row.assigned_at,
                started_at=row.started_at,
                approved_at=row.approved_at,
            )
        )
        if target == "SUBMITTED":
            # The finished video's link, or N/A (owner request 2026-12-02).
            link = (request.submission_url or "").strip()
            if link.upper() in ("N/A", "NA"):
                link = "N/A"
            elif not link:
                raise AuthenticationError(
                    422,
                    "SUBMISSION_LINK_REQUIRED",
                    "Add the link to the finished video, or choose N/A.",
                )
            elif not valid_video_url(link):
                raise AuthenticationError(
                    422,
                    "SUBMISSION_LINK_INVALID",
                    "Enter a valid video link beginning with https://, or choose N/A.",
                )
            updates["submission_url"] = link
            updates["draft_video_url"] = None
            updates["submission_version"] = row.submission_version + 1
            # Each submission gets its own one reminder to the client (owner request 2026-12-08).
            updates["client_reminded_at"] = None
        elif target in CLOSED_STATUSES:
            updates["draft_video_url"] = None
        note = request.note
        if overriding:
            updates["submission_url"] = row.versioned_submission_url
            note = (
                note
                or f"Approved by the Admin with changes still open on V{row.submission_version}"
            )
        return TaskMutation(updates=updates, status_change=(row.status, target, note))

    def _change_responses(
        self, task_id: UUID, client_view: bool = False
    ) -> list[TaskChangeResponse]:
        """The rounds of changes on a task; `client_view`: only the client's own notes."""
        try:
            rows = self.changes.list_for_task(task_id)
        except Exception:  # noqa: BLE001 - the task still opens without them
            logger.warning("Could not load the task's changes", exc_info=True)
            return []
        return [
            change_response(row)
            for row in rows
            if not client_view or row.requested_by_role == "CLIENT"
        ]

    def _submission_versions(self, company_id: UUID, row: TaskRow) -> list[TaskSubmissionVersion]:
        if not row.submission_version:
            return []
        return [
            TaskSubmissionVersion(**version.__dict__)
            for version in self.repository.submission_versions(company_id, row.id)
            if version.version <= row.submission_version
        ]

    def _mutate(self, company_id: UUID, task_id: UUID, actor_id: UUID, plan: object) -> None:
        try:
            self.repository.mutate_task(company_id, task_id, actor_id, plan)  # type: ignore[arg-type]
        except TaskNotFound as error:
            raise _not_found() from error
        except DuplicateSubmissionLink as error:
            raise AuthenticationError(
                422, "SUBMISSION_LINK_ALREADY_USED", "Share a new file link for the updated cut."
            ) from error
        self.events.changed(company_id)

    # -- content calendar tickets (Phase 13, owner request 2026-11-14) ----------------------

    def create_calendar_ticket(
        self,
        company_id: UUID,
        client_id: UUID,
        actor_id: UUID,
        title: str,
        description: str,
        due_date: date,
        priority: TaskPriority | None = None,
        service_id: UUID | None = None,
        assignee_id: UUID | None = None,
    ) -> UUID | None:
        """Turn a calendar entry into a Pending, unassigned task. The service is the one chosen
        on the entry (older entries: the one the client uses most with a client rate); priority is the one chosen on the entry, or
        comes from how soon the date is. A client with no rate yet still gets the task (owner
        report 2026-11-19: it must always reach the admin's To assign list), priced 0 with the
        reason "No client rate yet" so the admin sets the price while assigning.
        Returns None only when the client is inactive or the company has no active service."""
        values = self._calendar_ticket_values(
            company_id, client_id, title, description, due_date, priority, service_id, assignee_id
        )
        if values is None:
            return None
        return self.repository.create_task(company_id, actor_id, values, [])

    def _calendar_ticket_values(
        self,
        company_id: UUID,
        client_id: UUID,
        title: str,
        description: str,
        due_date: date,
        priority: TaskPriority | None,
        service_id: UUID | None,
        assignee_id: UUID | None,
        *,
        strict_assignment: bool = False,
    ) -> dict[str, Any] | None:
        client = self.repository.get_client(company_id, client_id)
        if client is None or client.status != "ACTIVE":
            return None
        # The service chosen on the entry (owner request 2026-11-20); old entries without one
        # fall back to the client's most used service.
        choices = (
            [service_id]
            if service_id is not None
            else self.repository.calendar_service_choices(company_id, client_id)
        )
        picked: tuple[ServiceRef, Decimal | None] | None = None
        for service_id in choices:
            service = self.repository.get_service(company_id, service_id)
            if service is None or service.status != "ACTIVE":
                continue
            rate = self.repository.current_rate(company_id, "CLIENT", client_id, service_id)
            if rate is not None:
                picked = (service, rate)
                break
            if picked is None:
                picked = (service, None)  # the fallback when no service has a rate
        if picked is None:
            return None
        service, rate = picked
        # A manager or employee who adds the video works on it (owner request 2026-11-26). Prices
        # are never theirs to set: the client rate and the manager's fixed rate fill in, and a
        # missing manager rate is left for the admin.
        person = None
        if assignee_id is not None:
            if strict_assignment:
                person = self._require_assignee(company_id, assignee_id)
                if rate is None:
                    raise AuthenticationError(
                        422,
                        "CLIENT_PRICE_REQUIRED",
                        "Set a client rate before assigning these videos.",
                    )
            else:
                person = self.repository.get_person(company_id, assignee_id)
        commission: tuple[Decimal | None, Decimal | None] = (None, None)
        if person is not None and person.role == "MANAGER":
            try:
                commission = self._commission_for(company_id, person, service.id, None)
            except AuthenticationError:
                if strict_assignment:
                    raise
        return {
            "source": "CALENDAR",
            "client_id": client_id,
            "service_id": service.id,
            "title": title[:200],
            "description": description[:5000],
            "priority": priority or calendar_priority(due_date, self._today(company_id)),
            "status": "ASSIGNED" if person else "PENDING",
            "assignee_user_id": person.id if person else None,
            "assignee_type": person.role if person else None,
            "monitor_user_id": None,
            "due_date": due_date,
            "client_pricing_model": service.client_pricing_model,
            "client_price_default": rate,
            "client_price_final": money(rate) if rate is not None else money(Decimal("0")),
            "client_price_reason": "" if rate is not None else NO_RATE_REASON,
            "commission_default": commission[0],
            "commission_final": commission[1],
            "commission_reason": "",
            "assigned_at": datetime.now(timezone.utc) if person else None,
        }

    def create_calendar_plan(
        self,
        company_id: UUID,
        client_id: UUID,
        actor_id: UUID,
        request: CalendarPlanCreate,
        assignee_id: UUID | None,
        *,
        admin_assignment: bool = False,
    ) -> tuple[CalendarPlanResponse, bool]:
        first = request.items[0]
        base = self._calendar_ticket_values(
            company_id,
            client_id,
            first.title,
            "From the client's content calendar.",
            first.entry_date,
            None,
            request.service_id,
            assignee_id,
            strict_assignment=admin_assignment,
        )
        if base is None:
            raise AuthenticationError(
                422, "PLAN_NOT_AVAILABLE", "Choose an active client and service."
            )
        today = self._today(company_id)
        rows = []
        for item in request.items:
            row = {
                **base,
                "title": item.title,
                "due_date": item.entry_date,
                "priority": calendar_priority(item.entry_date, today),
                "recorded": item.recorded,
                "calendar_entry_id": None,
            }
            if admin_assignment and not item.recorded:
                row.update(
                    status="PENDING",
                    assignee_user_id=None,
                    assignee_type=None,
                    assigned_at=None,
                    commission_default=None,
                    commission_final=None,
                )
            rows.append(row)
        fingerprint = sha256(request.model_dump_json().encode()).hexdigest()
        try:
            count, task_ids = self.repository.create_calendar_plan(
                company_id, actor_id, client_id, request.request_id, fingerprint, rows
            )
        except CalendarPlanConflict as error:
            raise AuthenticationError(409, "CALENDAR_PLAN_CONFLICT", str(error)) from error
        if task_ids:
            self.events.changed(company_id)
        return CalendarPlanResponse(count=count), bool(task_ids)

    def sync_calendar_ticket(
        self, company_id: UUID, task_id: UUID, actor_id: UUID, title: str, due_date: date
    ) -> None:
        """Keep the ticket's title, date and priority in step with the entry until work starts."""
        today = self._today(company_id)

        def plan(row: TaskRow) -> TaskMutation:
            if row.status not in ("PENDING", "ASSIGNED"):
                return TaskMutation()
            return TaskMutation(
                updates={
                    "title": title[:200],
                    "due_date": due_date,
                    "priority": calendar_priority(due_date, today),
                }
            )

        self._mutate(company_id, task_id, actor_id, plan)

    def change_calendar_ticket_service(
        self, company_id: UUID, task_id: UUID, actor_id: UUID, service_id: UUID
    ) -> None:
        """Move a not-yet-assigned ticket to the service now chosen on its calendar entry,
        with that service's client rate. Once assigned, the commission depends on the service,
        so it only changes on the task itself."""
        service = self.repository.get_service(company_id, service_id)
        if service is None:
            return

        def plan(row: TaskRow) -> TaskMutation:
            if row.status != "PENDING" or row.service_id == service.id:
                return TaskMutation()
            rate = self.repository.current_rate(company_id, "CLIENT", row.client_id, service.id)
            new_price = money(rate) if rate is not None else money(Decimal("0"))
            mutation = TaskMutation(
                updates={
                    "service_id": service.id,
                    "client_pricing_model": service.client_pricing_model,
                    "client_price_default": rate,
                    "client_price_final": new_price,
                    "client_price_reason": "" if rate is not None else NO_RATE_REASON,
                },
                status_change=(
                    row.status,
                    row.status,
                    f"Service changed from {row.service_name} to {service.name} on the calendar",
                ),
            )
            if money(row.client_price_final) != new_price:
                mutation.price_changes.append(
                    (
                        "CLIENT_PRICE",
                        row.client_price_final,
                        new_price,
                        f"Service changed to {service.name}",
                    )
                )
            return mutation

        self._mutate(company_id, task_id, actor_id, plan)

    def cancel_calendar_ticket(
        self,
        company_id: UUID,
        task_id: UUID,
        actor_id: UUID,
        note: str = "Removed from the client's calendar.",
        assigned_ok: bool = False,
    ) -> UUID | None:
        """Cancel the ticket of a removed entry, only while nobody has it yet. `assigned_ok`:
        also an assigned or started ticket (the video's service changed; owner decision
        2026-11-26), never approved or completed work. Returns who had it, if anyone."""
        had: dict[str, UUID | None] = {"assignee": None}

        def plan(row: TaskRow) -> TaskMutation:
            if row.status == "CANCELLED":
                return TaskMutation()
            if row.status in BILLABLE_STATUSES or (row.status != "PENDING" and not assigned_ok):
                raise AuthenticationError(
                    409,
                    "ENTRY_IN_PRODUCTION",
                    "Your agency has started this video, so it cannot be removed.",
                )
            had["assignee"] = row.assignee_user_id
            updates: dict[str, object] = {"status": "CANCELLED"}
            updates.update(
                status_timestamp_updates(
                    "CANCELLED",
                    datetime.now(timezone.utc),
                    assigned_at=row.assigned_at,
                    started_at=row.started_at,
                    approved_at=row.approved_at,
                )
            )
            return TaskMutation(updates=updates, status_change=(row.status, "CANCELLED", note))

        self._mutate(company_id, task_id, actor_id, plan)
        return had["assignee"]

    # -- worker workspace ------------------------------------------------------------------

    def list_worker_tasks(
        self, context: AuthContext, filters: WorkerTaskFilters
    ) -> WorkerTaskListResponse:
        company_id, _ = self._worker(context)
        today = self._today(company_id)
        levels = self._levels(company_id, context.user_id)
        rows, total = self.repository.list_worker_tasks(
            company_id, context.user_id, filters, client_ids=list(levels)
        )
        return WorkerTaskListResponse(
            items=[
                _view_only(self._worker_task(row, context.user_id, today, levels), context)
                for row in rows
            ],
            page=filters.page,
            page_size=filters.page_size,
            total=total,
            total_pages=max(1, (total + filters.page_size - 1) // filters.page_size),
        )

    # -- the dashboard's Today panel (owner request 2026-11-19) --------------------------------

    @staticmethod
    def _focus_action(row: TaskRow, item: FocusTask, today: date) -> FocusAction | None:
        if row.status in ("APPROVED", "COMPLETED"):
            if (
                row.calendar_posted is not False
                or row.calendar_date is None
                or row.calendar_date > today
            ):
                return None
            reason, owner, when = (
                "Ready to publish",
                "Publishing team",
                row.approved_at or row.updated_at,
            )
        elif row.status == "CANCELLED":
            return None
        elif row.blocked_reason and row.blocked_at:
            owners = {
                "CLIENT": row.client_name,
                "ADMIN": "Admin",
                "ASSIGNEE": row.assignee_name or "Editor",
                "MONITOR": row.monitor_name or "Monitor",
            }
            reason, owner, when = (
                row.blocked_reason,
                owners.get(row.blocked_by or "", "Admin"),
                row.blocked_at,
            )
        elif row.status == "SUBMITTED":
            reason, owner, when = (
                "Waiting for client approval",
                row.client_name,
                row.submitted_at or row.updated_at,
            )
        elif row.status == "REVIEW" and row.changes_open:
            reason, owner, when = "Changes requested", row.assignee_name or "Editor", row.updated_at
        elif row.status == "REVIEW":
            reason, owner, when = (
                "Waiting for internal review",
                row.monitor_name or "Admin",
                row.updated_at,
            )
        elif (
            row.calendar_recorded is False
            and row.calendar_date
            and row.calendar_date <= today + timedelta(days=7)
        ):
            reason, owner, when = "Waiting for recording", row.client_name, row.created_at
        elif row.status == "PENDING" and row.assignee_user_id is None:
            if row.due_date and row.due_date > today + timedelta(days=7):
                return None
            reason, owner, when = "Ready to assign", "Admin", row.created_at
        elif row.due_date and row.due_date <= today:
            reason, owner, when = (
                "Editing due",
                row.assignee_name or "Editor",
                row.started_at or row.assigned_at or row.created_at,
            )
        else:
            return None
        return FocusAction(
            **item.model_dump(),
            reason=reason,
            next_owner=owner,
            waiting_since=when if when.tzinfo else when.replace(tzinfo=timezone.utc),
        )

    def _focus(
        self, company_id: UUID, user_id: UUID | None, viewer: UUID, admin: bool
    ) -> TaskFocusResponse:
        """Overdue, due today, this week, and waiting for review, most urgent first. Work the
        person handed in (submitted / in review) waits on the reviewer: it shows under To review
        for the admin and the monitor, not as the assignee's own work."""
        today = self._today(company_id)
        rows = self.repository.focus(company_id, user_id, today + timedelta(days=7))
        result = TaskFocusResponse(
            today=today, overdue=[], due_today=[], this_week=[], to_review=[], to_assign=[]
        )
        for row in rows:
            role = None
            if not admin:
                role = "MONITOR" if row.monitor_user_id == viewer else "ASSIGNEE"
            item = FocusTask(
                id=row.id,
                code=f"TSK-{row.number:04d}",
                title=row.title,
                client_name=row.client_name,
                service_name=row.service_name,
                priority=row.priority,
                status=row.status,
                due_date=row.due_date,
                days_left=(row.due_date - today).days if row.due_date else None,
                assignee_name=row.assignee_name,
                monitor_name=row.monitor_name,
                my_role=role,
            )
            action = self._focus_action(row, item, today)
            if action is not None:
                result.needs_action.append(action)
            if row.status in CLOSED_STATUSES:
                continue
            if admin and row.status == "PENDING" and row.assignee_user_id is None:
                result.to_assign.append(item)  # waiting for the admin to pick someone
                continue
            if row.status in ("SUBMITTED", "REVIEW"):
                if admin or row.monitor_user_id == viewer:
                    result.to_review.append(item)
                continue
            if row.due_date is None:
                continue
            if row.due_date < today:
                result.overdue.append(item)
            elif row.due_date == today:
                result.due_today.append(item)
            else:
                result.this_week.append(item)
        return result

    def focus_admin(self, context: AuthContext) -> TaskFocusResponse:
        company_id = self._admin(context, "VIEW")
        return self._focus(company_id, None, context.user_id, True)

    def focus_worker(self, context: AuthContext) -> TaskFocusResponse:
        company_id, _ = self._worker(context)
        return self._focus(company_id, context.user_id, context.user_id, False)

    def get_worker_task(self, context: AuthContext, task_id: UUID) -> WorkerTaskDetailResponse:
        company_id, _ = self._worker(context)
        return _view_only(self._worker_detail(company_id, context.user_id, task_id), context)

    def change_status_worker(
        self, context: AuthContext, task_id: UUID, request: TaskStatusChangeRequest
    ) -> WorkerTaskDetailResponse:
        company_id, _ = self._worker(context)
        if not validate_user_action_access(str(context.user_id), context.role, "TASKS", "EDIT"):
            raise AuthenticationError(
                403, "TASKS_EDIT_REQUIRED", "Tasks edit permission is required."
            )

        previous: dict[str, str] = {}
        levels = self._levels(company_id, context.user_id)

        def plan(row: TaskRow) -> TaskMutation:
            role = self._worker_role(row, context.user_id, levels)
            if role is None:
                raise _not_found()
            previous["status"] = row.status
            return self._status_plan(row, role, request)

        self._mutate(company_id, task_id, context.user_id, plan)
        self.events.status_changed(
            company_id, task_id, context.user_id, previous.get("status"), by_admin=False
        )
        return self._worker_detail(company_id, context.user_id, task_id)

    # -- comments and files (admin and workers) ----------------------------------------------

    def add_comment(
        self, context: AuthContext, task_id: UUID, request: TaskCommentRequest
    ) -> list[TaskCommentResponse]:
        company_id = self._comment_access(context, task_id)
        self.repository.add_comment(company_id, task_id, context.user_id, request.content)
        self.events.commented(company_id, task_id, context.user_id, request.content)
        return [
            TaskCommentResponse(**item.__dict__) for item in self.repository.list_comments(task_id)
        ]

    def _comment_access(self, context: AuthContext, task_id: UUID) -> UUID:
        if context.role == "COMPANY_ADMIN":
            company_id = self._admin(context, "VIEW")
            self._load(company_id, task_id)
            return company_id
        company_id, _ = self._worker(context)
        _, role = self._load_for_worker(company_id, context.user_id, task_id)
        if role == "CLIENT_READ":
            raise AuthenticationError(
                403, "READ_ONLY_ACCESS", "You can view this client's tasks but not comment on them."
            )
        return company_id

    def upload_file(
        self, context: AuthContext, task_id: UUID, kind: TaskFileKind, upload: UploadFile
    ) -> list[TaskFileResponse]:
        if context.role == "COMPANY_ADMIN":
            company_id = self._admin(context, "EDIT")
            self._load(company_id, task_id)
        else:
            company_id, _ = self._worker(context)
            row, role = self._load_for_worker(company_id, context.user_id, task_id)
            if role not in ("ASSIGNEE", "CLIENT_WRITE") or kind != "DELIVERABLE":
                raise AuthenticationError(
                    403,
                    "UPLOAD_NOT_ALLOWED",
                    "Only the assigned person or someone with write access to this client can "
                    "upload, and only finished work (deliverables).",
                )
            if row.status not in _WORKING_STATUSES:
                raise AuthenticationError(
                    409, "TASK_CLOSED", "Files cannot be added after a task is approved or closed."
                )
        stored = self.storage.save(company_id, task_id, upload)
        try:
            self.repository.add_file(
                company_id,
                task_id,
                context.user_id,
                kind,
                stored.file_name,
                stored.storage_path,
                stored.mime_type,
                stored.size_bytes,
            )
        except Exception:
            self.storage.delete(stored.storage_path)
            raise
        self.events.file_added(company_id, task_id, context.user_id, stored.file_name, kind)
        _, _, files = self._shared_detail(task_id)
        return files

    def file_for_download(
        self, context: AuthContext, task_id: UUID, file_id: UUID
    ) -> tuple[Path, str, str]:
        if context.role == "COMPANY_ADMIN":
            company_id = self._admin(context, "VIEW")
        else:
            company_id, _ = self._worker(context)
            self._load_for_worker(company_id, context.user_id, task_id)
        record = self.repository.get_file(company_id, task_id, file_id)
        if record is None:
            raise AuthenticationError(404, "FILE_NOT_FOUND", "File was not found.")
        return self.storage.path_for(record.storage_path), record.file_name, record.mime_type

    # -- deleting a task with a mailed code (owner request 2026-11-28) -----------------------

    _DELETE_CODE_MINUTES = 10
    _DELETE_CODE_TRIES = 5

    def _deletable(self, company_id: UUID, task_id: UUID) -> TaskRow:
        row = self._load(company_id, task_id)
        if self.repository.task_source(company_id, task_id) != "TASKS_PAGE":
            raise AuthenticationError(
                409,
                "TASK_FROM_CALENDAR",
                "This task came from a client's content calendar, so it cannot be deleted here.",
            )
        if row.status in BILLABLE_STATUSES:
            raise AuthenticationError(
                409,
                "TASK_DELIVERED",
                "This video is already delivered and billed, so it cannot be deleted.",
            )
        return row

    @staticmethod
    def _code_key(company_id: UUID, user_id: UUID, task_id: UUID) -> str:
        return f"task-delete:{company_id}:{user_id}:{task_id}"

    def request_delete_code(self, context: AuthContext, task_id: UUID) -> TaskDeleteCodeResponse:
        """Mail a 6-digit code to the Admin's own Gmail; the task is deleted only with it."""
        import hashlib
        import secrets

        from app.core.settings import settings
        from app.services import realtime
        from app.services.outbound_mail import deliver, user_email

        company_id = self._admin(context, "DELETE")
        row = self._deletable(company_id, task_id)
        gmail = (user_email(context.user_id) or "").strip()
        domain = "@" + settings.internal_email_domain.strip().lower().lstrip("@")
        if not gmail or gmail.lower().endswith(domain):
            raise AuthenticationError(
                409,
                "GMAIL_REQUIRED",
                "Add your Gmail in My Profile first: the delete code is sent there.",
            )
        code = f"{secrets.randbelow(1_000_000):06d}"
        key = self._code_key(company_id, context.user_id, task_id)
        seconds = self._DELETE_CODE_MINUTES * 60
        try:
            store = realtime._redis()
            store.set(key, hashlib.sha256(code.encode()).hexdigest(), ex=seconds)
            store.delete(f"{key}:tries")
        except Exception as error:  # noqa: BLE001
            raise AuthenticationError(
                503, "CODE_UNAVAILABLE", "Could not create a code right now. Please try again."
            ) from error
        deliver(
            company_id,
            to_email=gmail,
            user_id=None,
            subject=f"Your code to delete {row.code}: {code}",
            title="Confirm deleting a task",
            lines=[
                f"Use this code to delete {row.code} \u201c{row.title}\u201d ({row.client_name}).",
                f"It works for {self._DELETE_CODE_MINUTES} minutes. If you did not ask for it, "
                "ignore this mail: nothing is deleted without the code.",
            ],
            rows=[("Code", code), ("Task", f"{row.code} · {row.title}")],
            eyebrow="Security",
            # The dev site sends no outside mail: the code also lands in the Admin's mailbox there.
            mailbox_user=None if settings.mail_delivery_enabled else context.user_id,
        )
        name, _, host = gmail.partition("@")
        return TaskDeleteCodeResponse(
            sent_to=f"{name[:2]}{'•' * max(len(name) - 2, 2)}@{host}",
            expires_in_minutes=self._DELETE_CODE_MINUTES,
        )

    def delete_task_with_code(self, context: AuthContext, task_id: UUID, code: str) -> None:
        import hashlib
        import hmac

        from app.services import realtime

        company_id = self._admin(context, "DELETE")
        row = self._deletable(company_id, task_id)
        key = self._code_key(company_id, context.user_id, task_id)
        try:
            store = realtime._redis()
            expected = store.get(key)
            tries = int(store.incr(f"{key}:tries"))
            store.expire(f"{key}:tries", self._DELETE_CODE_MINUTES * 60)
        except Exception as error:  # noqa: BLE001
            raise AuthenticationError(
                503, "CODE_UNAVAILABLE", "Could not check the code right now. Please try again."
            ) from error
        if expected is None or tries > self._DELETE_CODE_TRIES:
            raise AuthenticationError(
                410, "CODE_EXPIRED", "This code has expired. Ask for a new one."
            )
        given = hashlib.sha256(code.strip().encode()).hexdigest()
        stored = expected.decode() if isinstance(expected, bytes) else str(expected)
        if not hmac.compare_digest(given, stored):
            raise AuthenticationError(422, "CODE_WRONG", "That code is not right. Check the mail.")
        store.delete(key, f"{key}:tries")
        paths = self.repository.delete_task(company_id, task_id)
        if paths is None:
            raise AuthenticationError(
                409, "TASK_NOT_DELETABLE", "This task can no longer be deleted. Refresh the page."
            )
        for path in paths:
            self.storage.delete(path)
        logger.info("Task %s (%s) deleted by %s", row.code, task_id, context.user_id)
        self.events.changed(company_id)

    def delete_file(
        self, context: AuthContext, task_id: UUID, file_id: UUID
    ) -> list[TaskFileResponse]:
        if context.role == "COMPANY_ADMIN":
            company_id = self._admin(context, "EDIT")
            record = self.repository.get_file(company_id, task_id, file_id)
        else:
            company_id, _ = self._worker(context)
            row, role = self._load_for_worker(company_id, context.user_id, task_id)
            record = self.repository.get_file(company_id, task_id, file_id)
            if record is not None and (
                role not in ("ASSIGNEE", "CLIENT_WRITE")
                or record.uploaded_by_id != context.user_id
                or row.status not in _WORKING_STATUSES
            ):
                raise AuthenticationError(
                    403,
                    "DELETE_NOT_ALLOWED",
                    "You can only remove your own uploads while the task is still in progress.",
                )
        if record is None:
            raise AuthenticationError(404, "FILE_NOT_FOUND", "File was not found.")
        self.repository.delete_file(company_id, file_id)
        self.storage.delete(record.storage_path)
        _, _, files = self._shared_detail(task_id)
        return files

    def is_ready(self) -> bool:
        return self.repository.is_ready()


task_service = TaskService(events=TaskEvents())
