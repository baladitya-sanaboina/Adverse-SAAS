"""Rounds of changes asked on submitted work (owner request 2026-12-08)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from app.database.connectivity import database_pool


@dataclass(frozen=True)
class ChangeRow:
    id: UUID
    task_id: UUID
    round: int
    requested_by_id: UUID
    requested_by_name: str
    requested_by_role: str
    body: str
    video_timestamp: str | None
    voice_path: str | None
    voice_mime: str | None
    voice_seconds: int | None
    voice_transcript: str | None
    image_path: str | None
    image_mime: str | None
    image_name: str | None
    created_at: datetime
    resolved_at: datetime | None
    submission_version: int | None = None


@dataclass(frozen=True)
class NewChange:
    round: int
    requested_by_id: UUID
    requested_by_role: str
    body: str
    video_timestamp: str | None = None
    voice_path: str | None = None
    voice_mime: str | None = None
    voice_seconds: int | None = None
    image_path: str | None = None
    image_mime: str | None = None
    image_name: str | None = None
    submission_version: int | None = None


@dataclass(frozen=True)
class ReminderRow:
    task_id: UUID
    company_id: UUID


_COLUMNS = (
    "r.id, r.task_id, r.round, r.requested_by_id, u.name, r.requested_by_role, r.body, "
    "r.video_timestamp, r.voice_path, r.voice_mime, r.voice_seconds, r.voice_transcript, "
    "r.image_path, r.image_mime, r.image_name, r.created_at, r.resolved_at, r.submission_version"
)


class TaskChangeRepository:
    def list_for_task(self, task_id: UUID) -> list[ChangeRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_COLUMNS} FROM task_change_requests r "
                "JOIN users u ON u.id = r.requested_by_id "
                "WHERE r.task_id = %s ORDER BY r.round, r.created_at, r.id",
                (task_id,),
            )
            return [ChangeRow(*row) for row in cursor.fetchall()]

    def get(self, company_id: UUID, task_id: UUID, change_id: UUID) -> ChangeRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_COLUMNS} FROM task_change_requests r "
                "JOIN users u ON u.id = r.requested_by_id "
                "WHERE r.company_id = %s AND r.task_id = %s AND r.id = %s",
                (company_id, task_id, change_id),
            )
            row = cursor.fetchone()
            return ChangeRow(*row) if row else None

    @staticmethod
    def insert_change(
        cursor: Any, company_id: UUID, task_id: UUID, change_id: UUID, change: NewChange
    ) -> None:
        cursor.execute(
            """
            INSERT INTO task_change_requests (id, company_id, task_id, round, requested_by_id,
              requested_by_role, body, video_timestamp, voice_path, voice_mime, voice_seconds,
              image_path, image_mime, image_name, submission_version, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """,
            (
                change_id,
                company_id,
                task_id,
                change.round,
                change.requested_by_id,
                change.requested_by_role,
                change.body,
                change.video_timestamp,
                change.voice_path,
                change.voice_mime,
                change.voice_seconds,
                change.image_path,
                change.image_mime,
                change.image_name,
                change.submission_version,
            ),
        )

    @staticmethod
    def resolve_open(cursor: Any, company_id: UUID, task_id: UUID) -> None:
        """Close the round in the same transaction as the resubmission or approval."""
        cursor.execute(
            "UPDATE task_change_requests SET resolved_at = NOW() "
            "WHERE company_id = %s AND task_id = %s AND resolved_at IS NULL",
            (company_id, task_id),
        )

    def user_name(self, user_id: UUID) -> str | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute("SELECT name FROM users WHERE id = %s", (user_id,))
            row = cursor.fetchone()
            return str(row[0]) if row and row[0] else None

    def claim_review_reminders(
        self, minutes: int, skip_companies: set[UUID] | None = None
    ) -> list[ReminderRow]:
        """Submitted videos the client has not answered for `minutes`, not yet reminded about
        this submission. Claimed in one UPDATE, so two workers never remind twice.
        `skip_companies`: companies in their quiet hours; their reminders wait."""
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE tasks t SET client_reminded_at = NOW()
                FROM clients c
                WHERE c.id = t.client_id AND c.user_id IS NOT NULL
                  AND t.status = 'SUBMITTED' AND t.client_reminded_at IS NULL
                  AND t.submitted_at IS NOT NULL
                  AND t.submitted_at <= NOW() - make_interval(mins => %s)
                  AND t.submitted_at > NOW() - INTERVAL '2 days'
                  AND NOT (t.company_id = ANY(%s::uuid[]))
                RETURNING t.id, t.company_id
                """,
                (minutes, list(skip_companies or ())),
            )
            return [ReminderRow(row[0], row[1]) for row in cursor.fetchall()]

    def client_review_task_ids(self, company_id: UUID, client_id: UUID) -> list[UUID]:
        """All active reviews, plus the latest twenty delivered videos."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                WITH active AS (
                  SELECT id, submitted_at AS sort_date, 0 AS group_order
                  FROM tasks WHERE company_id = %(company)s AND client_id = %(client)s
                    AND status IN ('SUBMITTED', 'REVIEW')
                ), latest AS (
                  SELECT id, COALESCE(approved_at, completed_at) AS sort_date, 1 AS group_order
                  FROM tasks WHERE company_id = %(company)s AND client_id = %(client)s
                    AND status IN ('APPROVED', 'COMPLETED') AND submission_version > 0
                  ORDER BY sort_date DESC NULLS LAST, id LIMIT 20
                )
                SELECT id FROM (SELECT * FROM active UNION ALL SELECT * FROM latest) v
                ORDER BY group_order, sort_date DESC NULLS LAST, id
                """,
                {"company": company_id, "client": client_id},
            )
            return [row[0] for row in cursor.fetchall()]

    def task_for_client_phone(self, task_id: UUID, phone_digits: str) -> tuple[UUID, UUID] | None:
        """(company id, client login user id) when this phone belongs to the task's client.
        Phones compare on their last 10 digits; the way they are typed varies."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT t.company_id, c.user_id FROM tasks t
                JOIN clients c ON c.id = t.client_id
                LEFT JOIN users u ON u.id = c.user_id
                WHERE t.id = %s AND c.user_id IS NOT NULL AND RIGHT(%s, 10) IN (
                  RIGHT(REGEXP_REPLACE(COALESCE(u.phone_number, ''), '[^0-9]', '', 'g'), 10),
                  RIGHT(REGEXP_REPLACE(COALESCE(c.phone, ''), '[^0-9]', '', 'g'), 10))
                """,
                (task_id, phone_digits),
            )
            row = cursor.fetchone()
            return (row[0], row[1]) if row else None
