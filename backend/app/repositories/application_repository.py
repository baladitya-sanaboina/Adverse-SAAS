import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.database.connectivity import database_pool
from app.repositories.mail_repository import MailRepository
from app.schemas.applications import (
    ApplicationFilters,
    ApplicationList,
    ApplicationReceipt,
    VideoEditorApplication,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApplicationNotice:
    application_id: UUID
    reference: str
    name: str

    @property
    def subject(self) -> str:
        return f"New Video Editor application · {self.reference}"

    @property
    def summary(self) -> str:
        name = " ".join(self.name.split())
        return f"{name} submitted a Video Editor application."

    @property
    def link(self) -> str:
        return f"/applications?search={self.reference}"


class SubmissionConflict(Exception):
    """The same submission key was already used for different answers."""


class ApplicationRepository:
    def create(
        self,
        company_id: UUID,
        submission_id: UUID,
        answers: dict[str, Any],
        salary_amount: int | None,
        inbox_recipient_id: UUID,
    ) -> tuple[ApplicationReceipt, UUID | None]:
        application_id = uuid4()
        reference = f"ADV-{application_id.hex[:16].upper()}"
        parameters = {
            "id": application_id,
            "company_id": company_id,
            "submission_id": submission_id,
            "reference": reference,
            "answers": Jsonb(answers),
            "salary_amount": salary_amount,
        }
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                INSERT INTO video_editor_applications
                  (id, company_id, submission_id, reference, answers, salary_amount,
                   careers_email_due_at)
                VALUES (%(id)s, %(company_id)s, %(submission_id)s,
                        %(reference)s, %(answers)s, %(salary_amount)s, NOW())
                ON CONFLICT (company_id, submission_id) DO NOTHING
                RETURNING reference, submitted_at
                """,
                parameters,
            )
            row = cursor.fetchone()
            if row is not None:
                notice = ApplicationNotice(application_id, reference, answers["name"])
                message_id = MailRepository().create(
                    company_id,
                    None,
                    [inbox_recipient_id],
                    notice.subject,
                    f"{notice.summary}\n\nReference: {reference}",
                    kind="SYSTEM",
                    link=notice.link,
                    category="PRIMARY",
                    connection=connection,
                )
                return ApplicationReceipt.model_validate(row), message_id

            cursor.execute(
                """
                SELECT reference, submitted_at FROM video_editor_applications
                WHERE company_id = %(company_id)s AND submission_id = %(submission_id)s
                  AND (deleted_at IS NOT NULL OR answers = %(answers)s)
                """,
                parameters,
            )
            row = cursor.fetchone()
            if row is None:
                raise SubmissionConflict
            return ApplicationReceipt.model_validate(row), None

    def delete(self, company_id: UUID, application_id: UUID) -> None:
        # Keep the receipt identity so a concurrent or late retry cannot recreate the answers.
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE video_editor_applications
                SET deleted_at = clock_timestamp(), answers = '{}'::jsonb,
                    salary_amount = NULL, careers_email_due_at = NULL
                WHERE company_id = %s AND id = %s AND deleted_at IS NULL
                """,
                (company_id, application_id),
            )

    def deliver_next_careers_email(self, send: Callable[[ApplicationNotice], bool]) -> bool:
        """Claim one due email for this worker and retain it for retry on SMTP failure."""
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT id, reference, answers ->> 'name' AS name, careers_email_attempts
                FROM video_editor_applications
                WHERE careers_email_due_at <= NOW()
                ORDER BY careers_email_due_at, id
                LIMIT 1 FOR UPDATE SKIP LOCKED
                """
            )
            row = cursor.fetchone()
            if row is None:
                return False

            notice = ApplicationNotice(row["id"], row["reference"], row["name"])
            try:
                delivered = send(notice)
            except Exception:
                logger.warning("Careers email failed for %s", notice.reference, exc_info=True)
                delay = timedelta(seconds=30 * 2 ** min(row["careers_email_attempts"], 7))
                cursor.execute(
                    """
                    UPDATE video_editor_applications
                    SET careers_email_due_at = clock_timestamp() + %s,
                        careers_email_attempts = careers_email_attempts + 1
                    WHERE id = %s
                    """,
                    (delay, notice.application_id),
                )
            else:
                cursor.execute(
                    """
                    UPDATE video_editor_applications
                    SET careers_email_due_at = NULL,
                        careers_email_sent_at = CASE WHEN %s THEN clock_timestamp() ELSE NULL END
                    WHERE id = %s
                    """,
                    (delivered, notice.application_id),
                )
            return True

    def list(self, company_id: UUID, filters: ApplicationFilters) -> ApplicationList:
        conditions: list[sql.Composable] = [
            sql.SQL("company_id = %(company_id)s"),
            sql.SQL("deleted_at IS NULL"),
        ]
        parameters = {
            **filters.model_dump(),
            "company_id": company_id,
            "offset": (filters.page - 1) * filters.page_size,
        }
        if filters.search:
            conditions.append(
                sql.SQL(
                    """
                    (
                        NOT EXISTS (
                            SELECT 1 FROM unnest(%(search_terms)s::text[]) AS terms(term)
                            WHERE STRPOS(LOWER(CONCAT_WS(' ', reference, answers ->> 'name',
                              answers ->> 'email', answers ->> 'phone', answers ->> 'city',
                              answers ->> 'lang', answers ->> 'types', answers ->> 'tools',
                              answers ->> 'extras', answers ->> 'level')), LOWER(term)) = 0
                        )
                        OR (%(phone_search)s <> '' AND
                            STRPOS(REGEXP_REPLACE(answers ->> 'phone', '[^0-9]', '', 'g'),
                              %(phone_search)s) > 0)
                    )
                    """
                )
            )
            parameters["search_terms"] = filters.search.split()
            parameters["phone_search"] = (
                re.sub(r"[^0-9]", "", filters.search)
                if re.fullmatch(r"[0-9+() .-]+", filters.search)
                else ""
            )
        for key in ("city", "lang"):
            if parameters[key]:
                conditions.append(
                    sql.SQL("STRPOS(LOWER(answers ->> {}), LOWER({})) > 0").format(
                        sql.Literal(key), sql.Placeholder(key)
                    )
                )
        for key in ("level", "start", "turn"):
            if parameters[key] is not None:
                conditions.append(
                    sql.SQL("answers ->> {} = {}").format(sql.Literal(key), sql.Placeholder(key))
                )
        if filters.setup is not None:
            conditions.append(sql.SQL("COALESCE(answers ->> 'setup', '') = %(setup)s"))
            if filters.setup == "Unanswered":
                parameters["setup"] = ""
        for field, key in (("types", "video_type"), ("tools", "tool"), ("extras", "extra")):
            if parameters[key] is not None:
                conditions.append(
                    sql.SQL("answers -> {} @> jsonb_build_array({}::text)").format(
                        sql.Literal(field), sql.Placeholder(key)
                    )
                )
        if filters.salary_min is not None:
            conditions.append(sql.SQL("salary_amount >= %(salary_min)s"))
        if filters.salary_max is not None:
            conditions.append(sql.SQL("salary_amount <= %(salary_max)s"))
        if filters.date_from is not None:
            conditions.append(
                sql.SQL("submitted_at >= (%(date_from)s::timestamp AT TIME ZONE 'Asia/Kolkata')")
            )
        if filters.date_to is not None:
            conditions.append(
                sql.SQL(
                    "submitted_at < (((%(date_to)s::date + 1)::timestamp) AT TIME ZONE 'Asia/Kolkata')"
                )
            )
        direction = sql.SQL("ASC" if filters.sort == "oldest" else "DESC")
        query = sql.SQL(
            """
            WITH matching AS (
                SELECT id, submitted_at FROM video_editor_applications WHERE {where}
            ), page AS (
                SELECT id, submitted_at FROM matching
                ORDER BY submitted_at {direction}, id {direction}
                LIMIT %(page_size)s OFFSET %(offset)s
            )
            SELECT a.id, a.reference, a.submitted_at, a.answers, a.salary_amount, counts.total
            FROM (SELECT COUNT(*) AS total FROM matching) counts
            LEFT JOIN page p ON TRUE
            LEFT JOIN video_editor_applications a ON a.id = p.id
            ORDER BY p.submitted_at {direction}, p.id {direction}
            """
        ).format(where=sql.SQL(" AND ").join(conditions), direction=direction)
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(query, parameters)
            rows = cursor.fetchall()
        return ApplicationList(
            items=[
                VideoEditorApplication.model_validate(
                    {
                        **row["answers"],
                        "id": row["id"],
                        "reference": row["reference"],
                        "submitted_at": row["submitted_at"],
                        "salary_amount": row["salary_amount"],
                    }
                )
                for row in rows
                if row["id"] is not None
            ],
            total=rows[0]["total"],
            page=filters.page,
            page_size=filters.page_size,
        )
