"""Database access for production tasks (docs/ProductionManagementPlan.md, section 6)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from app.database.connectivity import database_pool
from app.repositories.package_repository import package_charges_sql
from app.repositories.task_change_repository import NewChange, TaskChangeRepository
from app.schemas.production import TaskListFilters, WorkerTaskFilters

PricingScope = Literal["CLIENT", "MANAGER"]


def _one(cursor: Any) -> tuple[Any, ...]:
    """Fetch the single row an aggregate query always returns."""
    row = cursor.fetchone()
    if row is None:
        raise RuntimeError("Expected one row from an aggregate query.")
    return tuple(row)


_TASK_COLUMNS = """
    t.id, t.number, t.title, t.description, t.priority::text, t.status::text,
    t.client_id, c.name, c.code,
    t.service_id, s.name, s.code,
    t.assignee_user_id, a.name, t.assignee_type::text,
    t.monitor_user_id, m.name,
    t.due_date, t.currency, t.client_pricing_model::text,
    t.client_price_default, t.client_price_final, t.client_price_reason,
    t.commission_default, t.commission_final, t.commission_reason,
    cb.name, t.created_at, t.updated_at,
    t.assigned_at, t.started_at, t.submitted_at, t.approved_at, t.completed_at, t.cancelled_at,
    (SELECT COUNT(*) FROM task_files tf WHERE tf.task_id = t.id)::int,
    (SELECT COUNT(*) FROM task_comments tc WHERE tc.task_id = t.id)::int,
    t.package_id, t.submission_url, a.profile_image_url,
    (SELECT COALESCE(MAX(r.round), 0) FROM task_change_requests r WHERE r.task_id = t.id)::int,
    EXISTS (SELECT 1 FROM task_change_requests r WHERE r.task_id = t.id AND r.resolved_at IS NULL),
    t.client_reminded_at, t.submission_version, t.estimate_minutes, t.blocked_reason,
    t.blocked_by, t.blocked_at, t.draft_video_url, v.url
"""
_TASK_FROM = """
    FROM tasks t
    JOIN clients c ON c.id = t.client_id
    JOIN company_services s ON s.id = t.service_id
    LEFT JOIN users a ON a.id = t.assignee_user_id
    LEFT JOIN users m ON m.id = t.monitor_user_id
    JOIN users cb ON cb.id = t.created_by_id
    LEFT JOIN task_submission_versions v ON v.task_id = t.id AND v.version = t.submission_version
"""
# Columns a task mutation may write. Anything else is rejected before SQL is built.
_UPDATABLE_COLUMNS = frozenset(
    {
        "title",
        "description",
        "priority",
        "status",
        "due_date",
        "estimate_minutes",
        "blocked_reason",
        "blocked_by",
        "blocked_at",
        "assignee_user_id",
        "assignee_type",
        "monitor_user_id",
        "service_id",
        "client_pricing_model",
        "client_price_default",
        "client_price_final",
        "client_price_reason",
        "package_id",
        "commission_default",
        "commission_final",
        "commission_reason",
        "assigned_at",
        "started_at",
        "submitted_at",
        "approved_at",
        "completed_at",
        "cancelled_at",
        "submission_url",
        "draft_video_url",
        "submission_version",
        "client_reminded_at",
    }
)
_ENUM_CASTS = {
    "priority": '"TaskPriority"',
    "status": '"TaskStatus"',
    "assignee_type": '"TaskAssigneeType"',
    "client_pricing_model": '"ServicePricingModel"',
}


@dataclass(frozen=True)
class TaskAssetsRow:
    """What the client (or admin) gave with the video in the content calendar."""

    entry_id: UUID
    reference_url: str | None
    script_url: str | None
    pdf_url: str | None
    notes: str | None
    script_file_name: str | None
    recorded: bool
    from_client: bool
    caption: str = ""
    thumbnail_url: str = ""
    instagram_post_url: str = ""
    youtube_post_url: str = ""
    video_url: str | None = None  # the recorded (raw) video (owner request 2026-12-11)


@dataclass(frozen=True)
class TaskRow:
    id: UUID
    number: int
    title: str
    description: str
    priority: str
    status: str
    client_id: UUID
    client_name: str
    client_code: str
    service_id: UUID
    service_name: str
    service_code: str
    assignee_user_id: UUID | None
    assignee_name: str | None
    assignee_type: str | None
    monitor_user_id: UUID | None
    monitor_name: str | None
    due_date: date | None
    currency: str
    client_pricing_model: str
    client_price_default: Decimal | None
    client_price_final: Decimal
    client_price_reason: str
    commission_default: Decimal | None
    commission_final: Decimal | None
    commission_reason: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    assigned_at: datetime | None
    started_at: datetime | None
    submitted_at: datetime | None
    approved_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    files_count: int = 0
    comments_count: int = 0
    package_id: UUID | None = None  # set when a monthly package covered this video
    submission_url: str | None = None  # link to the finished video, or "N/A" (2026-12-02)
    assignee_image_url: str | None = None  # assignee's profile photo, shown on task cards
    change_round: int = 0  # how many rounds of changes were asked (2026-12-08)
    changes_open: bool = False  # in Review with changes asked and not yet resubmitted
    client_reminded_at: datetime | None = None  # the one reminder for this submission
    submission_version: int = 0
    estimate_minutes: int | None = None
    blocked_reason: str | None = None
    blocked_by: str | None = None
    blocked_at: datetime | None = None
    draft_video_url: str | None = None
    versioned_submission_url: str | None = None
    calendar_recorded: bool | None = None
    calendar_posted: bool | None = None
    calendar_date: date | None = None

    @property
    def code(self) -> str:
        return f"TSK-{self.number:04d}"


@dataclass(frozen=True)
class ClientRef:
    id: UUID
    name: str
    code: str
    status: str


@dataclass(frozen=True)
class ServiceRef:
    id: UUID
    name: str
    code: str
    status: str
    client_pricing_model: str


@dataclass(frozen=True)
class PersonRow:
    id: UUID
    name: str
    role: str  # MANAGER or EMPLOYEE
    code: str
    email: str


@dataclass(frozen=True)
class HistoryRow:
    id: UUID
    from_status: str | None
    to_status: str
    note: str
    actor_name: str
    created_at: datetime


@dataclass(frozen=True)
class PriceChangeRow:
    id: UUID
    field: str
    old_amount: Decimal | None
    new_amount: Decimal | None
    reason: str
    actor_name: str
    created_at: datetime


@dataclass(frozen=True)
class CommentRow:
    id: UUID
    author_id: UUID
    author_name: str
    content: str
    created_at: datetime


@dataclass(frozen=True)
class FileRow:
    id: UUID
    task_id: UUID
    kind: str
    file_name: str
    storage_path: str
    mime_type: str
    size_bytes: int
    uploaded_by_id: UUID
    uploaded_by_name: str
    created_at: datetime


@dataclass(frozen=True)
class BudgetTotals:
    total: Decimal
    used: Decimal
    committed: Decimal


@dataclass
class TaskMutation:
    """Changes to apply to a locked task row in one transaction."""

    updates: dict[str, Any] = field(default_factory=dict)
    status_change: tuple[str | None, str, str] | None = None  # (from, to, note)
    price_changes: list[tuple[str, Decimal | None, Decimal | None, str]] = field(
        default_factory=list
    )  # (field, old, new, reason)
    change_request: tuple[UUID, NewChange] | None = None


class TaskNotFound(Exception):
    pass


class DuplicateSubmissionLink(Exception):
    pass


@dataclass(frozen=True)
class SubmissionVersionRow:
    version: int
    url: str | None
    submitted_at: datetime
    approved_at: datetime | None


class CalendarPlanConflict(Exception):
    pass


class TaskRepository:
    @staticmethod
    def _task(row: tuple[Any, ...]) -> TaskRow:
        return TaskRow(*row)

    # -- reference lookups ---------------------------------------------------------------

    def company_currency(self, company_id: UUID) -> str:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            return self._company_currency(cursor, company_id)

    @staticmethod
    def _company_currency(cursor: Any, company_id: UUID) -> str:
        cursor.execute(
            "SELECT COALESCE(NULLIF(currency,''),'INR') FROM company_tenant_defaults "
            "WHERE company_id=%s",
            (company_id,),
        )
        row = cursor.fetchone()
        return str(row[0]).upper() if row and row[0] else "INR"

    def get_client(self, company_id: UUID, client_id: UUID) -> ClientRef | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id,name,code,status::text FROM clients WHERE id=%s AND company_id=%s",
                (client_id, company_id),
            )
            row = cursor.fetchone()
            return ClientRef(*row) if row else None

    def user_app_role(self, user_id: UUID) -> str:
        """ADMIN, MANAGER, EMPLOYEE or CLIENT: the app this person signs in to."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT r.code FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = %s",
                (user_id,),
            )
            row = cursor.fetchone()
        code = str(row[0]) if row else ""
        return {
            "COMPANY_MANAGER": "MANAGER",
            "COMPANY_EMPLOYEE": "EMPLOYEE",
            "COMPANY_CLIENT": "CLIENT",
        }.get(code, "ADMIN")

    def get_client_for_user(self, company_id: UUID, user_id: UUID) -> ClientRef | None:
        """The client this login belongs to. A login whose client was never linked (owner report
        2026-12-02: some clients saw no calendar) is linked now from its invitation, when that
        client has no login yet."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id,name,code,status::text FROM clients WHERE user_id=%s AND company_id=%s",
                (user_id, company_id),
            )
            row = cursor.fetchone()
            if row is not None:
                return ClientRef(*row)
            cursor.execute(
                """
                UPDATE clients c SET user_id=%(user)s, updated_at=NOW()
                WHERE c.company_id=%(company)s AND c.user_id IS NULL AND c.id = (
                  SELECT i.client_id FROM company_invitations i
                  WHERE i.company_id=%(company)s AND i.user_id=%(user)s AND i.client_id IS NOT NULL
                  ORDER BY i.created_at DESC LIMIT 1
                )
                RETURNING c.id, c.name, c.code, c.status::text
                """,
                {"user": user_id, "company": company_id},
            )
            linked = cursor.fetchone()
            return ClientRef(*linked) if linked else None

    def get_service(self, company_id: UUID, service_id: UUID) -> ServiceRef | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id,name,code,status::text,client_pricing_model::text "
                "FROM company_services WHERE id=%s AND company_id=%s",
                (service_id, company_id),
            )
            row = cursor.fetchone()
            return ServiceRef(*row) if row else None

    _PERSON_SQL = """
        SELECT u.id, u.name,
            CASE r.code WHEN 'COMPANY_MANAGER' THEN 'MANAGER' ELSE 'EMPLOYEE' END,
            COALESCE(e.employee_code, ''), u.email
        FROM users u
        JOIN roles r ON r.id = u.role_id
        LEFT JOIN employees e ON e.user_id = u.id AND e.company_id = u.company_id
        WHERE u.company_id = %s
          AND r.code IN ('COMPANY_MANAGER', 'COMPANY_EMPLOYEE')
          AND u.status IN ('ACTIVE', 'PENDING_VERIFICATION')
    """

    # Who a task can be given to (owner request 2026-11-28: the Admin does some tasks too).
    _ASSIGNEE_SQL = """
        SELECT u.id, u.name,
            CASE r.code WHEN 'COMPANY_MANAGER' THEN 'MANAGER'
                        WHEN 'COMPANY_ADMIN' THEN 'ADMIN' ELSE 'EMPLOYEE' END,
            COALESCE(e.employee_code, ''), u.email
        FROM users u
        JOIN roles r ON r.id = u.role_id
        LEFT JOIN employees e ON e.user_id = u.id AND e.company_id = u.company_id
        WHERE u.company_id = %s
          AND r.code IN ('COMPANY_MANAGER', 'COMPANY_EMPLOYEE', 'COMPANY_ADMIN')
          AND u.status IN ('ACTIVE', 'PENDING_VERIFICATION')
    """

    def get_assignee(self, company_id: UUID, user_id: UUID) -> PersonRow | None:
        """An active Manager, Employee or Admin of the company."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(self._ASSIGNEE_SQL + " AND u.id = %s", (company_id, user_id))
            row = cursor.fetchone()
            return PersonRow(*row) if row else None

    def list_assignees(self, company_id: UUID) -> list[PersonRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._ASSIGNEE_SQL + " ORDER BY r.code = 'COMPANY_ADMIN' DESC, u.name",
                (company_id,),
            )
            return [PersonRow(*row) for row in cursor.fetchall()]

    def get_person(self, company_id: UUID, user_id: UUID) -> PersonRow | None:
        """An active Manager or Employee of the company."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(self._PERSON_SQL + " AND u.id = %s", (company_id, user_id))
            row = cursor.fetchone()
            return PersonRow(*row) if row else None

    def assignee_workload(
        self,
        company_id: UUID,
        user_id: UUID,
        week_end: date,
        exclude_task_id: UUID | None,
    ) -> tuple[int, int, int] | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.weekly_capacity_minutes,
                       COALESCE(SUM(COALESCE(t.estimate_minutes, 60)) FILTER (WHERE t.id IS NOT NULL), 0),
                       COUNT(t.id)
                FROM users u
                LEFT JOIN tasks t ON t.company_id = u.company_id AND t.assignee_user_id = u.id
                    AND (t.due_date IS NULL OR t.due_date <= %(week_end)s)
                    AND t.id IS DISTINCT FROM %(exclude)s::uuid
                    AND (t.status IN ('ASSIGNED', 'IN_PROGRESS') OR (t.status = 'REVIEW' AND EXISTS (
                        SELECT 1 FROM task_change_requests r WHERE r.task_id=t.id AND r.resolved_at IS NULL
                    )))
                WHERE u.company_id = %(company)s AND u.id = %(user)s
                GROUP BY u.id
                """,
                {
                    "company": company_id,
                    "user": user_id,
                    "week_end": week_end,
                    "exclude": exclude_task_id,
                },
            )
            row = cursor.fetchone()
            return (int(row[0]), int(row[1]), int(row[2])) if row else None

    def set_assignee_capacity(self, company_id: UUID, user_id: UUID, capacity: int) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET weekly_capacity_minutes=%s, updated_at=NOW() WHERE company_id=%s AND id=%s",
                (capacity, company_id, user_id),
            )
            return cursor.rowcount == 1

    def get_person_any_status(self, company_id: UUID, user_id: UUID) -> PersonRow | None:
        """A Manager or Employee of the company, including deactivated people (for history)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.id, u.name,
                    CASE r.code WHEN 'COMPANY_MANAGER' THEN 'MANAGER' ELSE 'EMPLOYEE' END,
                    COALESCE(e.employee_code, ''), u.email
                FROM users u
                JOIN roles r ON r.id = u.role_id
                LEFT JOIN employees e ON e.user_id = u.id AND e.company_id = u.company_id
                WHERE u.company_id = %s AND u.id = %s
                  AND r.code IN ('COMPANY_MANAGER', 'COMPANY_EMPLOYEE')
                """,
                (company_id, user_id),
            )
            row = cursor.fetchone()
            return PersonRow(*row) if row else None

    def task_assets(self, company_id: UUID, task_id: UUID) -> TaskAssetsRow | None:
        """The content calendar entry behind a task, if any (owner request 2026-12-03)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT e.id, NULLIF(e.reference_url, ''), NULLIF(e.script_url, ''),
                       NULLIF(e.pdf_url, ''), NULLIF(e.notes, ''), e.script_file_name,
                       e.recorded, (c.user_id IS NOT NULL AND e.created_by_id = c.user_id),
                       e.caption, e.thumbnail_url, e.instagram_post_url, e.youtube_post_url,
                       NULLIF(e.video_url, '')
                FROM content_calendar_entries e JOIN clients c ON c.id = e.client_id
                WHERE e.company_id=%s AND e.task_id=%s
                ORDER BY e.created_at LIMIT 1
                """,
                (company_id, task_id),
            )
            row = cursor.fetchone()
            return TaskAssetsRow(*row) if row else None

    def list_people(self, company_id: UUID) -> list[PersonRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(self._PERSON_SQL + " ORDER BY u.name", (company_id,))
            return [PersonRow(*row) for row in cursor.fetchall()]

    def current_rate(
        self, company_id: UUID, scope: PricingScope, subject_id: UUID, service_id: UUID
    ) -> Decimal | None:
        """The configured rate in effect right now (client price or manager commission)."""
        subject_column = "client_id" if scope == "CLIENT" else "manager_user_id"
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT amount FROM service_pricing
                WHERE company_id=%s AND scope=%s::"ServicePricingScope"
                  AND {subject_column}=%s AND service_id=%s
                  AND effective_from <= NOW()
                  AND (effective_to IS NULL OR effective_to > NOW())
                ORDER BY effective_from DESC, created_at DESC
                LIMIT 1
                """,
                (company_id, scope, subject_id, service_id),
            )
            row = cursor.fetchone()
            return Decimal(row[0]) if row else None

    def calendar_service_choices(self, company_id: UUID, client_id: UUID) -> list[UUID]:
        """Active services, the ones this client has used most first (Phase 13 tickets)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.id FROM company_services s
                WHERE s.company_id = %(company)s AND s.status::text = 'ACTIVE'
                ORDER BY (
                  SELECT COUNT(*) FROM tasks t
                  WHERE t.company_id = %(company)s AND t.client_id = %(client)s
                    AND t.service_id = s.id
                ) DESC, s.name
                """,
                {"company": company_id, "client": client_id},
            )
            return [row[0] for row in cursor.fetchall()]

    def budget_totals(
        self, company_id: UUID, client_id: UUID, exclude_task_id: UUID | None = None
    ) -> BudgetTotals:
        """Budget total, used (approved work) and committed (open work) for one client.
        The budget is the money the client paid (owner decision 2026-11-28); the task form still
        read the old budget entries and said "No budget is set" (owner report 2026-12-03)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                  (SELECT COALESCE(SUM(amount),0) FROM client_payments
                     WHERE company_id=%(company)s AND client_id=%(client)s),
                  COALESCE(SUM(client_price_final) FILTER (
                     WHERE status IN ('APPROVED','COMPLETED')),0)
                  + (SELECT COALESCE(SUM(pk.amount),0) FROM {package_charges_sql()} pk
                     WHERE pk.client_id = %(client)s),
                  COALESCE(SUM(client_price_final) FILTER (
                     WHERE status NOT IN ('APPROVED','COMPLETED','CANCELLED')),0)
                FROM tasks
                WHERE company_id=%(company)s AND client_id=%(client)s
                  AND (%(exclude)s::uuid IS NULL OR id <> %(exclude)s::uuid)
                """,
                {"company": company_id, "client": client_id, "exclude": exclude_task_id},
            )
            row = _one(cursor)
            return BudgetTotals(Decimal(row[0]), Decimal(row[1]), Decimal(row[2]))

    # -- reads -----------------------------------------------------------------------------

    def submission_versions(self, company_id: UUID, task_id: UUID) -> list[SubmissionVersionRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT v.version, v.url, v.submitted_at, v.approved_at "
                "FROM task_submission_versions v JOIN tasks t ON t.id = v.task_id "
                "WHERE t.company_id = %s AND t.id = %s ORDER BY v.version DESC",
                (company_id, task_id),
            )
            return [SubmissionVersionRow(*row) for row in cursor.fetchall()]

    def get_task(self, company_id: UUID, task_id: UUID) -> TaskRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_TASK_COLUMNS} {_TASK_FROM} WHERE t.company_id=%s AND t.id=%s",
                (company_id, task_id),
            )
            row = cursor.fetchone()
            return self._task(row) if row else None

    def review_tasks(
        self, company_id: UUID, user_id: UUID | None, approved_limit: int = 30
    ) -> list[tuple[TaskRow, int]]:
        """The team's Reviews page (owner request 2026-12-11): every task with a video in review
        (Submitted or Review), plus the latest approved videos, each with its count of changes
        not yet done. user_id None: the whole company (Admin); otherwise only the tasks this
        person is assigned to or monitors."""
        mine = (
            ""
            if user_id is None
            else " AND (assignee_user_id = %(user)s OR monitor_user_id = %(user)s)"
        )
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH picked AS (
                  (SELECT id, 0 AS group_order, submitted_at AS sort_date FROM tasks
                   WHERE company_id = %(company)s AND status IN ('SUBMITTED', 'REVIEW'){mine})
                  UNION ALL
                  (SELECT id, 1, COALESCE(approved_at, completed_at) FROM tasks
                   WHERE company_id = %(company)s AND status IN ('APPROVED', 'COMPLETED')
                     AND submission_version > 0{mine}
                   ORDER BY COALESCE(approved_at, completed_at) DESC NULLS LAST, id
                   LIMIT %(approved)s)
                )
                SELECT {_TASK_COLUMNS},
                  (SELECT COUNT(*) FROM task_change_requests r
                   WHERE r.task_id = t.id AND r.resolved_at IS NULL)::int
                {_TASK_FROM}
                JOIN picked p ON p.id = t.id
                WHERE t.company_id = %(company)s
                ORDER BY p.group_order, p.sort_date DESC NULLS LAST, t.number DESC
                """,
                {"company": company_id, "user": user_id, "approved": approved_limit},
            )
            return [(self._task(row[:-1]), int(row[-1])) for row in cursor.fetchall()]

    def list_tasks(
        self, company_id: UUID, filters: TaskListFilters, today: date
    ) -> tuple[list[TaskRow], int]:
        clauses = ["t.company_id = %(company)s"]
        params: dict[str, Any] = {"company": company_id, "today": today}
        if filters.status:
            clauses.append('t.status = %(status)s::"TaskStatus"')
            params["status"] = filters.status
        if filters.client_id:
            clauses.append("t.client_id = %(client)s")
            params["client"] = filters.client_id
        if filters.service_id:
            clauses.append("t.service_id = %(service)s")
            params["service"] = filters.service_id
        if filters.assignee_user_id:
            clauses.append("t.assignee_user_id = %(assignee)s")
            params["assignee"] = filters.assignee_user_id
        if filters.overdue_only:
            clauses.append(
                "t.due_date < %(today)s AND t.status NOT IN ('APPROVED','COMPLETED','CANCELLED')"
            )
        if filters.search:
            clauses.append(
                "(t.title ILIKE %(search)s OR c.name ILIKE %(search)s "
                "OR ('TSK-' || LPAD(t.number::text, 4, '0')) ILIKE %(search)s)"
            )
            params["search"] = f"%{filters.search}%"
        return self._page(clauses, params, filters.page, filters.page_size)

    def list_worker_tasks(
        self,
        company_id: UUID,
        user_id: UUID,
        filters: WorkerTaskFilters,
        client_ids: list[UUID] | None = None,
    ) -> tuple[list[TaskRow], int]:
        """`client_ids`: the clients this person has access to (scope CLIENT lists all their
        tasks)."""
        clauses = ["t.company_id = %(company)s"]
        params: dict[str, Any] = {
            "company": company_id,
            "user": user_id,
            "clients": client_ids or [],
        }
        if filters.role == "ASSIGNEE":
            clauses.append("t.assignee_user_id = %(user)s")
        elif filters.role == "MONITOR":
            clauses.append("t.monitor_user_id = %(user)s")
        elif filters.role == "CLIENT":
            clauses.append("t.client_id = ANY(%(clients)s)")
        else:
            clauses.append("(t.assignee_user_id = %(user)s OR t.monitor_user_id = %(user)s)")
        if filters.client_id is not None:
            clauses.append("t.client_id = %(client)s")
            params["client"] = filters.client_id
        if filters.status:
            clauses.append('t.status = %(status)s::"TaskStatus"')
            params["status"] = filters.status
        if filters.search:
            clauses.append("(t.title ILIKE %(search)s OR c.name ILIKE %(search)s)")
            params["search"] = f"%{filters.search}%"
        return self._page(clauses, params, filters.page, filters.page_size)

    def focus(self, company_id: UUID, user_id: UUID | None, until: date) -> list[TaskRow]:
        """Open tasks due up to `until` (overdue included) and tasks waiting for review, most
        urgent first (owner request 2026-11-19). user_id None: every task (admin); otherwise
        the tasks this person is assigned to or monitors."""
        clauses = [
            "t.company_id = %(company)s",
            "((t.status NOT IN ('APPROVED','COMPLETED','CANCELLED') "
            "AND (t.due_date <= %(until)s OR t.status IN ('SUBMITTED','REVIEW') "
            "OR (t.status = 'PENDING' AND t.assignee_user_id IS NULL) OR t.blocked_at IS NOT NULL)) "
            "OR (t.status IN ('APPROVED','COMPLETED') AND calendar.posted = FALSE "
            "AND calendar.entry_date <= (%(until)s::date - 7)))",
        ]
        params: dict[str, Any] = {"company": company_id, "until": until, "user": user_id}
        if user_id is not None:
            clauses.append("(t.assignee_user_id = %(user)s OR t.monitor_user_id = %(user)s)")
        where = " AND ".join(clauses)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_TASK_COLUMNS}, calendar.recorded, calendar.posted, calendar.entry_date
                {_TASK_FROM}
                LEFT JOIN LATERAL (
                    SELECT e.recorded, (e.posted_instagram OR e.posted_youtube) AS posted, e.entry_date
                    FROM content_calendar_entries e
                    WHERE e.company_id=t.company_id AND e.task_id=t.id AND NOT e.no_post
                    ORDER BY e.entry_date, e.id LIMIT 1
                ) calendar ON TRUE
                WHERE {where}
                ORDER BY
                  CASE WHEN t.status IN ('APPROVED','COMPLETED') THEN 1 ELSE 0 END,
                  CASE t.priority WHEN 'URGENT' THEN 0 WHEN 'HIGH' THEN 1
                    WHEN 'MEDIUM' THEN 2 ELSE 3 END,
                  t.due_date ASC NULLS LAST, t.number
                LIMIT 300
                """,
                params,
            )
            return [self._task(row) for row in cursor.fetchall()]

    def _page(
        self, clauses: list[str], params: dict[str, Any], page: int, page_size: int
    ) -> tuple[list[TaskRow], int]:
        where = " AND ".join(clauses)
        params = {**params, "limit": page_size, "offset": (page - 1) * page_size}
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) {_TASK_FROM} WHERE {where}", params)
            total = int(_one(cursor)[0])
            cursor.execute(
                f"""
                SELECT {_TASK_COLUMNS} {_TASK_FROM} WHERE {where}
                ORDER BY
                  CASE WHEN t.status IN ('APPROVED','COMPLETED','CANCELLED') THEN 1 ELSE 0 END,
                  t.due_date ASC NULLS LAST, t.created_at DESC
                LIMIT %(limit)s OFFSET %(offset)s
                """,
                params,
            )
            return [self._task(row) for row in cursor.fetchall()], total

    def list_history(self, task_id: UUID) -> list[HistoryRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT h.id,h.from_status::text,h.to_status::text,h.note,u.name,h.created_at "
                "FROM task_status_history h JOIN users u ON u.id=h.actor_id "
                "WHERE h.task_id=%s ORDER BY h.created_at, h.id",
                (task_id,),
            )
            return [HistoryRow(*row) for row in cursor.fetchall()]

    def list_price_changes(self, task_id: UUID) -> list[PriceChangeRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT p.id,p.field::text,p.old_amount,p.new_amount,p.reason,u.name,p.created_at "
                "FROM task_price_changes p JOIN users u ON u.id=p.actor_id "
                "WHERE p.task_id=%s ORDER BY p.created_at, p.id",
                (task_id,),
            )
            return [PriceChangeRow(*row) for row in cursor.fetchall()]

    def list_comments(self, task_id: UUID) -> list[CommentRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT tc.id,tc.author_id,u.name,tc.content,tc.created_at "
                "FROM task_comments tc JOIN users u ON u.id=tc.author_id "
                "WHERE tc.task_id=%s ORDER BY tc.created_at, tc.id",
                (task_id,),
            )
            return [CommentRow(*row) for row in cursor.fetchall()]

    _FILE_SELECT = (
        "SELECT f.id,f.task_id,f.kind::text,f.file_name,f.storage_path,f.mime_type,f.size_bytes,"
        "f.uploaded_by_id,u.name,f.created_at FROM task_files f JOIN users u ON u.id=f.uploaded_by_id "
    )

    def list_files(self, task_id: UUID) -> list[FileRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._FILE_SELECT + "WHERE f.task_id=%s ORDER BY f.kind, f.created_at",
                (task_id,),
            )
            return [FileRow(*row) for row in cursor.fetchall()]

    def get_file(self, company_id: UUID, task_id: UUID, file_id: UUID) -> FileRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                self._FILE_SELECT + "WHERE f.company_id=%s AND f.task_id=%s AND f.id=%s",
                (company_id, task_id, file_id),
            )
            row = cursor.fetchone()
            return FileRow(*row) if row else None

    # -- writes ----------------------------------------------------------------------------

    def create_task(
        self,
        company_id: UUID,
        actor_id: UUID,
        values: dict[str, Any],
        price_changes: list[tuple[str, Decimal | None, Decimal | None, str]],
    ) -> UUID:
        """Insert a task with the next per-company number, its first status entry and any
        manual price changes, all in one transaction."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            self._lock_numbering(cursor, company_id)
            return self._insert_task(cursor, company_id, actor_id, values, price_changes)

    @staticmethod
    def _lock_numbering(cursor: Any, company_id: UUID) -> None:
        # Serialize numbering per company so two tasks never get the same number.
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('tasks:' || %s::text))", (company_id,)
        )

    def create_calendar_plan(
        self,
        company_id: UUID,
        actor_id: UUID,
        client_id: UUID,
        request_id: UUID,
        fingerprint: str,
        rows: list[dict[str, Any]],
    ) -> tuple[int, list[UUID]]:
        """Create a linked batch once. The client can retry the same request after a timeout."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            self._lock_numbering(cursor, company_id)
            cursor.execute(
                "SELECT fingerprint, item_count FROM calendar_plan_batches "
                "WHERE company_id=%s AND actor_id=%s AND request_id=%s",
                (company_id, actor_id, request_id),
            )
            previous = cursor.fetchone()
            if previous:
                if previous[0] != fingerprint:
                    raise CalendarPlanConflict("This batch ID already belongs to a different plan.")
                return int(previous[1]), []
            task_ids = []
            for row in rows:
                cursor.execute(
                    "SELECT 1 FROM content_calendar_entries "
                    "WHERE company_id=%s AND client_id=%s AND entry_date=%s AND NOT no_post "
                    "AND LOWER(BTRIM(title)) = LOWER(%s)",
                    (company_id, client_id, row["due_date"], row["title"]),
                )
                if cursor.fetchone():
                    raise CalendarPlanConflict(
                        f'“{row["title"]}” is already planned for {row["due_date"]:%d %b %Y}.'
                    )
                task_ids.append(self._insert_task(cursor, company_id, actor_id, row, []))
            cursor.execute(
                "INSERT INTO calendar_plan_batches (company_id, actor_id, request_id, fingerprint, item_count) "
                "VALUES (%s, %s, %s, %s, %s)",
                (company_id, actor_id, request_id, fingerprint, len(task_ids)),
            )
            return len(task_ids), task_ids

    def _insert_task(
        self,
        cursor: Any,
        company_id: UUID,
        actor_id: UUID,
        values: dict[str, Any],
        price_changes: list[tuple[str, Decimal | None, Decimal | None, str]],
    ) -> UUID:
        task_id = uuid4()
        cursor.execute(
            "SELECT COALESCE(MAX(number),0)+1 FROM tasks WHERE company_id=%s", (company_id,)
        )
        number = int(_one(cursor)[0])
        currency = self._company_currency(cursor, company_id)
        cursor.execute(
            """
            INSERT INTO tasks(
                id, company_id, number, client_id, service_id, title, description,
                priority, status, assignee_user_id, assignee_type, monitor_user_id, due_date,
                currency, client_pricing_model, client_price_default, client_price_final,
                client_price_reason, commission_default, commission_final, commission_reason,
                created_by_id, assigned_at, source, estimate_minutes, created_at, updated_at
            ) VALUES (
                %(id)s, %(company)s, %(number)s, %(client_id)s, %(service_id)s, %(title)s,
                %(description)s, %(priority)s::"TaskPriority", %(status)s::"TaskStatus",
                %(assignee_user_id)s, %(assignee_type)s::"TaskAssigneeType",
                %(monitor_user_id)s, %(due_date)s, %(currency)s,
                %(client_pricing_model)s::"ServicePricingModel", %(client_price_default)s,
                %(client_price_final)s, %(client_price_reason)s, %(commission_default)s,
                %(commission_final)s, %(commission_reason)s, %(actor)s, %(assigned_at)s,
                %(source)s, %(estimate_minutes)s, NOW(), NOW()
            )
            """,
            {
                **values,
                "source": values.get("source", "TASKS_PAGE"),
                "estimate_minutes": values.get("estimate_minutes"),
                "id": task_id,
                "company": company_id,
                "number": number,
                "currency": currency,
                "actor": actor_id,
            },
        )
        self._insert_history(
            cursor, company_id, task_id, actor_id, None, str(values["status"]), "Task created"
        )
        for change in price_changes:
            self._insert_price_change(cursor, company_id, task_id, actor_id, change)
        if "recorded" in values:
            # Tasks-page creates store progress in the linked calendar row in this transaction.
            # Reuse the draft/source entry when it still belongs to this client and is unlinked.
            cursor.execute(
                """
                WITH linked AS (
                    UPDATE content_calendar_entries
                    SET task_id = %(task)s, title = %(title)s, service_id = %(service_id)s,
                        entry_date = %(due_date)s, recorded = %(recorded)s,
                        reference_url = COALESCE(%(reference_url)s, reference_url),
                        video_url = COALESCE(%(video_url)s, video_url),
                        pdf_url = COALESCE(%(pdf_url)s, pdf_url), updated_at = NOW()
                    WHERE id = %(calendar_entry_id)s AND company_id = %(company)s
                      AND client_id = %(client_id)s AND task_id IS NULL AND NOT no_post
                    RETURNING id
                )
                INSERT INTO content_calendar_entries
                    (id, company_id, client_id, created_by_id, service_id, entry_date,
                     title, recorded, task_id, reference_url, video_url, pdf_url, updated_at)
                SELECT %(entry)s, %(company)s, %(client_id)s, %(actor)s, %(service_id)s,
                       %(due_date)s, %(title)s, %(recorded)s, %(task)s,
                       COALESCE(%(reference_url)s, ''), COALESCE(%(video_url)s, ''),
                       COALESCE(%(pdf_url)s, ''), NOW()
                WHERE NOT EXISTS (SELECT 1 FROM linked)
                """,
                {
                    "reference_url": None,
                    "video_url": None,
                    "pdf_url": None,
                    **values,
                    "entry": uuid4(),
                    "task": task_id,
                    "company": company_id,
                    "actor": actor_id,
                },
            )
        return task_id

    def task_source(self, company_id: UUID, task_id: UUID) -> str | None:
        """TASKS_PAGE, CALENDAR or IMPORT: where the task was made (2026-11-28)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT source FROM tasks WHERE company_id=%s AND id=%s", (company_id, task_id)
            )
            row = cursor.fetchone()
            return str(row[0]) if row else None

    def delete_task(self, company_id: UUID, task_id: UUID) -> list[str] | None:
        """Delete a Tasks-page task that is not delivered, with its calendar row, comments,
        history and files (owner request 2026-11-28). Returns the stored file paths to remove,
        or None when the task is gone, delivered or not from the Tasks page (checked again
        under a row lock so nothing changes in between)."""
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT status::text, source FROM tasks WHERE company_id=%s AND id=%s FOR UPDATE",
                (company_id, task_id),
            )
            row = cursor.fetchone()
            if row is None or row[0] in ("APPROVED", "COMPLETED") or row[1] != "TASKS_PAGE":
                return None
            cursor.execute(
                "SELECT storage_path FROM task_files WHERE company_id=%s AND task_id=%s",
                (company_id, task_id),
            )
            paths = [str(item[0]) for item in cursor.fetchall()]
            cursor.execute(
                "DELETE FROM content_calendar_entries WHERE company_id=%s AND task_id=%s",
                (company_id, task_id),
            )
            cursor.execute("DELETE FROM tasks WHERE company_id=%s AND id=%s", (company_id, task_id))
            return paths

    def mutate_task(
        self,
        company_id: UUID,
        task_id: UUID,
        actor_id: UUID,
        plan: Callable[[TaskRow], TaskMutation],
    ) -> None:
        """Lock the task, let ``plan`` decide the change (it may raise to abort), then apply it.

        Locking first means two people acting at once cannot both move the task from the same
        status or both approve it.
        """
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM tasks WHERE company_id = %s AND id = %s FOR UPDATE",
                (company_id, task_id),
            )
            if cursor.fetchone() is None:
                raise TaskNotFound()
            # Read the submission and changes rows after acquiring the lock so both reflect
            # any earlier revision transaction that committed while we waited.
            cursor.execute(
                f"SELECT {_TASK_COLUMNS} {_TASK_FROM} " "WHERE t.company_id=%s AND t.id=%s",
                (company_id, task_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise TaskNotFound()
            task = self._task(row)
            mutation = plan(task)
            video_link = mutation.updates.get(
                "submission_url" if "submission_version" in mutation.updates else "draft_video_url"
            )
            if video_link and video_link != "N/A":
                cursor.execute(
                    "SELECT 1 FROM task_submission_versions WHERE task_id = %s AND url = %s",
                    (task_id, video_link),
                )
                if cursor.fetchone() is not None:
                    raise DuplicateSubmissionLink()
            if mutation.updates:
                unknown = set(mutation.updates) - _UPDATABLE_COLUMNS
                if unknown:
                    raise ValueError(f"Columns not allowed: {sorted(unknown)}")
                assignments = []
                for column in mutation.updates:
                    cast = f"::{_ENUM_CASTS[column]}" if column in _ENUM_CASTS else ""
                    assignments.append(f"{column} = %({column})s{cast}")
                cursor.execute(
                    f"UPDATE tasks SET {', '.join(assignments)}, updated_at = NOW() "
                    "WHERE id = %(task_id)s",
                    {**mutation.updates, "task_id": task_id},
                )
            if mutation.status_change is not None:
                from_status, to_status, note = mutation.status_change
                self._insert_history(
                    cursor, company_id, task_id, actor_id, from_status, to_status, note
                )
                if to_status == "SUBMITTED" and "submission_version" in mutation.updates:
                    cursor.execute(
                        "INSERT INTO task_submission_versions (task_id, version, url, submitted_at) "
                        "VALUES (%s, %s, %s, %s)",
                        (
                            task_id,
                            mutation.updates["submission_version"],
                            video_link,
                            mutation.updates["submitted_at"],
                        ),
                    )
                    TaskChangeRepository.resolve_open(cursor, company_id, task_id)
                if to_status in ("APPROVED", "COMPLETED"):
                    # An Admin approval over open changes closes them (owner decision 2026-12-11).
                    TaskChangeRepository.resolve_open(cursor, company_id, task_id)
                if to_status in ("APPROVED", "COMPLETED") and task.submission_version:
                    cursor.execute(
                        "UPDATE task_submission_versions SET approved_at = COALESCE(approved_at, NOW()) "
                        "WHERE task_id = %s AND version = %s",
                        (task_id, task.submission_version),
                    )
            for change in mutation.price_changes:
                self._insert_price_change(cursor, company_id, task_id, actor_id, change)
            if mutation.change_request is not None:
                change_id, details = mutation.change_request
                TaskChangeRepository.insert_change(cursor, company_id, task_id, change_id, details)

    def add_comment(self, company_id: UUID, task_id: UUID, author_id: UUID, content: str) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO task_comments(id,company_id,task_id,author_id,content,created_at,"
                "updated_at) VALUES(%s,%s,%s,%s,%s,NOW(),NOW())",
                (uuid4(), company_id, task_id, author_id, content),
            )

    def add_file(
        self,
        company_id: UUID,
        task_id: UUID,
        uploader_id: UUID,
        kind: str,
        file_name: str,
        storage_path: str,
        mime_type: str,
        size_bytes: int,
    ) -> UUID:
        file_id = uuid4()
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO task_files(id,company_id,task_id,kind,file_name,storage_path,"
                'mime_type,size_bytes,uploaded_by_id,created_at) VALUES(%s,%s,%s,%s::"TaskFileKind",'
                "%s,%s,%s,%s,%s,NOW())",
                (
                    file_id,
                    company_id,
                    task_id,
                    kind,
                    file_name,
                    storage_path,
                    mime_type,
                    size_bytes,
                    uploader_id,
                ),
            )
        return file_id

    def delete_file(self, company_id: UUID, file_id: UUID) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM task_files WHERE company_id=%s AND id=%s", (company_id, file_id)
            )

    @staticmethod
    def _insert_history(
        cursor: Any,
        company_id: UUID,
        task_id: UUID,
        actor_id: UUID,
        from_status: str | None,
        to_status: str,
        note: str,
    ) -> None:
        cursor.execute(
            "INSERT INTO task_status_history(id,company_id,task_id,from_status,to_status,actor_id,"
            'note,created_at) VALUES(%s,%s,%s,%s::"TaskStatus",%s::"TaskStatus",%s,%s,NOW())',
            (uuid4(), company_id, task_id, from_status, to_status, actor_id, note),
        )

    @staticmethod
    def _insert_price_change(
        cursor: Any,
        company_id: UUID,
        task_id: UUID,
        actor_id: UUID,
        change: tuple[str, Decimal | None, Decimal | None, str],
    ) -> None:
        field_name, old_amount, new_amount, reason = change
        cursor.execute(
            "INSERT INTO task_price_changes(id,company_id,task_id,field,old_amount,new_amount,"
            'reason,actor_id,created_at) VALUES(%s,%s,%s,%s::"TaskPriceField",%s,%s,%s,%s,NOW())',
            (uuid4(), company_id, task_id, field_name, old_amount, new_amount, reason, actor_id),
        )

    def is_ready(self) -> bool:
        try:
            with database_pool.connection(timeout=2) as connection, connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.tasks') IS NOT NULL")
                row = cursor.fetchone()
                return bool(row and row[0])
        except Exception:
            return False
