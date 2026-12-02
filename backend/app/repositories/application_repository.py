import re
from typing import Any
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.database.connectivity import database_pool
from app.schemas.applications import (
    ApplicationFilters,
    ApplicationList,
    ApplicationReceipt,
    VideoEditorApplication,
)


class SubmissionConflict(Exception):
    """The same submission key was already used for different answers."""


class ApplicationRepository:
    def create(
        self,
        company_id: UUID,
        submission_id: UUID,
        answers: dict[str, Any],
        salary_amount: int | None,
    ) -> ApplicationReceipt:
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
                  (id, company_id, submission_id, reference, answers, salary_amount)
                VALUES (%(id)s, %(company_id)s, %(submission_id)s,
                        %(reference)s, %(answers)s, %(salary_amount)s)
                ON CONFLICT (company_id, submission_id) DO NOTHING
                RETURNING reference, submitted_at
                """,
                parameters,
            )
            row = cursor.fetchone()
            if row is not None:
                return ApplicationReceipt.model_validate(row)

            cursor.execute(
                """
                SELECT reference, submitted_at FROM video_editor_applications
                WHERE company_id = %(company_id)s AND submission_id = %(submission_id)s
                  AND answers = %(answers)s
                """,
                parameters,
            )
            row = cursor.fetchone()
            if row is None:
                raise SubmissionConflict
            return ApplicationReceipt.model_validate(row)

    def list(self, company_id: UUID, filters: ApplicationFilters) -> ApplicationList:
        conditions: list[sql.Composable] = [sql.SQL("company_id = %(company_id)s")]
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
                        STRPOS(LOWER(CONCAT_WS(' ', reference, answers ->> 'name',
                          answers ->> 'email', answers ->> 'phone', answers ->> 'city')),
                          LOWER(%(search)s)) > 0
                        OR (%(phone_search)s <> '' AND
                            STRPOS(REGEXP_REPLACE(answers ->> 'phone', '[^0-9]', '', 'g'),
                              %(phone_search)s) > 0)
                    )
                    """
                )
            )
            parameters["phone_search"] = (
                re.sub(r"[^0-9]", "", filters.search)
                if re.fullmatch(r"[0-9+() .-]+", filters.search)
                else ""
            )
        if filters.city:
            conditions.append(sql.SQL("STRPOS(LOWER(answers ->> 'city'), LOWER(%(city)s)) > 0"))
        for key in ("level", "start", "turn", "setup"):
            if parameters[key] is not None:
                conditions.append(
                    sql.SQL("answers ->> {} = {}").format(sql.Literal(key), sql.Placeholder(key))
                )
        for field, key in (("types", "video_type"), ("tools", "tool"), ("extras", "extra")):
            if parameters[key] is not None:
                conditions.append(
                    sql.SQL("answers -> {} @> jsonb_build_array({}::text)").format(
                        sql.Literal(field), sql.Placeholder(key)
                    )
                )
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
