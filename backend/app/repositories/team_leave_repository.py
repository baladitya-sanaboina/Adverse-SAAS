from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.database.connectivity import database_pool
from app.schemas.team_leave import LeaveCreate, LeaveDuration, LeaveReview, LeaveStatus

WEEKDAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
DEFAULT_WORKING_DAYS = WEEKDAYS[:5]
_FIELDS = "id, user_id, start_date, end_date, duration::text, status::text, reason, decision_note, created_at, decided_at"


@dataclass(frozen=True)
class WorkSchedule:
    timezone: str
    working_days: tuple[str, ...]

    def today(self) -> date:
        try:
            zone = ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError:
            zone = ZoneInfo("UTC")
        return datetime.now(zone).date()

    def is_working_day(self, day: date) -> bool:
        return WEEKDAYS[day.weekday()] in self.working_days


@dataclass(frozen=True)
class LeaveRow:
    id: UUID
    user_id: UUID
    start_date: date
    end_date: date
    duration: LeaveDuration
    status: LeaveStatus
    reason: str
    decision_note: str
    created_at: datetime
    decided_at: datetime | None


class OverlappingLeave(ValueError):
    pass


class LeaveAlreadyDecided(ValueError):
    pass


class TeamLeaveRepository:
    def work_schedule(self, company_id: UUID) -> WorkSchedule:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COALESCE(NULLIF(d.timezone, ''), NULLIF(c.timezone, ''), 'UTC'),
                       d.working_days
                FROM companies c
                LEFT JOIN company_tenant_defaults d ON d.company_id = c.id
                WHERE c.id = %s
                """,
                (company_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return WorkSchedule("UTC", DEFAULT_WORKING_DAYS)
        return WorkSchedule(row[0], tuple(row[1] or DEFAULT_WORKING_DAYS))

    def my_requests(
        self, company_id: UUID, user_id: UUID, offset: int, limit: int
    ) -> tuple[list[LeaveRow], int]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_FIELDS} FROM team_leave_requests WHERE company_id = %s AND user_id = %s "
                "ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                (company_id, user_id, limit, offset),
            )
            requests = [LeaveRow(*row) for row in cursor.fetchall()]
            cursor.execute(
                "SELECT COUNT(*) FROM team_leave_requests WHERE company_id = %s AND user_id = %s",
                (company_id, user_id),
            )
            count = cursor.fetchone()
        return requests, int(count[0]) if count is not None else 0

    def calendar_requests(self, company_id: UUID, start: date, end: date) -> list[LeaveRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_FIELDS} FROM team_leave_requests WHERE company_id = %s "
                "AND (status = 'PENDING' OR (start_date <= %s AND end_date >= %s)) "
                "ORDER BY start_date, created_at, id",
                (company_id, end, start),
            )
            return [LeaveRow(*row) for row in cursor.fetchall()]

    def create(self, company_id: UUID, user_id: UUID, request: LeaveCreate) -> LeaveRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            # Serialize requests by worker so simultaneous requests cannot reserve the same date.
            cursor.execute(
                """
                SELECT u.id FROM users u JOIN roles r ON r.id = u.role_id
                WHERE u.company_id = %s AND u.id = %s AND u.status = 'ACTIVE'
                    AND r.code IN ('COMPANY_MANAGER', 'COMPANY_EMPLOYEE') FOR UPDATE OF u
                """,
                (company_id, user_id),
            )
            if cursor.fetchone() is None:
                return None
            cursor.execute(
                "SELECT 1 FROM team_leave_requests WHERE company_id = %s AND user_id = %s "
                "AND status IN ('PENDING', 'APPROVED') AND start_date <= %s AND end_date >= %s LIMIT 1",
                (company_id, user_id, request.end_date, request.start_date),
            )
            if cursor.fetchone() is not None:
                raise OverlappingLeave()
            cursor.execute(
                "INSERT INTO team_leave_requests "
                "(id, company_id, user_id, start_date, end_date, duration, reason) "
                f"VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING {_FIELDS}",
                (
                    uuid4(),
                    company_id,
                    user_id,
                    request.start_date,
                    request.end_date,
                    request.duration,
                    request.reason,
                ),
            )
            inserted = cursor.fetchone()
            assert inserted is not None
            return LeaveRow(*inserted)

    def decide(
        self, company_id: UUID, request_id: UUID, admin_id: UUID, review: LeaveReview
    ) -> LeaveRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE team_leave_requests SET status = %s, decision_note = %s, "
                "decided_by_id = %s, decided_at = NOW() "
                "WHERE company_id = %s AND id = %s AND user_id <> %s AND status = 'PENDING' "
                f"RETURNING {_FIELDS}",
                (review.status, review.decision_note, admin_id, company_id, request_id, admin_id),
            )
            updated = cursor.fetchone()
            if updated is not None:
                return LeaveRow(*updated)
            cursor.execute(
                "SELECT 1 FROM team_leave_requests WHERE company_id = %s AND id = %s AND user_id <> %s",
                (company_id, request_id, admin_id),
            )
            if cursor.fetchone() is not None:
                raise LeaveAlreadyDecided()
            return None

    def approved_full_day_ranges(
        self, company_id: UUID, user_id: UUID, start: date, end: date
    ) -> list[tuple[date, date]]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT GREATEST(start_date, %s), LEAST(end_date, %s) FROM team_leave_requests "
                "WHERE company_id = %s AND user_id = %s AND status = 'APPROVED' "
                "AND duration = 'FULL_DAY' AND start_date <= %s AND end_date >= %s ORDER BY start_date",
                (start, end, company_id, user_id, end, start),
            )
            return [(row[0], row[1]) for row in cursor.fetchall()]

    def approved_on(self, company_id: UUID, user_id: UUID, day: date) -> LeaveDuration | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT duration::text FROM team_leave_requests "
                "WHERE company_id = %s AND user_id = %s AND status = 'APPROVED' "
                "AND start_date <= %s AND end_date >= %s LIMIT 1",
                (company_id, user_id, day, day),
            )
            row = cursor.fetchone()
            return row[0] if row is not None else None


team_leave_repository = TeamLeaveRepository()
