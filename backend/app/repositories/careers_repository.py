from uuid import UUID, uuid4

from psycopg.rows import dict_row

from app.database.connectivity import database_pool
from app.schemas.careers import CareerOpening, CareerOpeningFields, StaffCareerOpening


class CareerRepository:
    def list_staff(self, company_id: UUID) -> list[StaffCareerOpening]:
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT o.id, o.title, o.location, o.employment_type, o.description,
                       o.positions, o.is_open, o.application_form, o.updated_at,
                       COALESCE(a.application_count, 0) AS application_count
                FROM career_openings o
                LEFT JOIN (
                    SELECT opening_id, COUNT(*) AS application_count
                    FROM video_editor_applications
                    WHERE company_id = %s AND deleted_at IS NULL
                    GROUP BY opening_id
                ) a ON a.opening_id = o.id
                WHERE o.company_id = %s AND o.deleted_at IS NULL
                ORDER BY o.is_open DESC, o.created_at DESC, o.id
                """,
                (company_id, company_id),
            )
            return [StaffCareerOpening.model_validate(row) for row in cursor.fetchall()]

    def list_public(self, company_id: UUID) -> list[CareerOpening]:
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                SELECT id, title, location, employment_type, description,
                       positions, is_open, application_form, updated_at
                FROM career_openings
                WHERE company_id = %s AND is_open AND deleted_at IS NULL
                ORDER BY created_at DESC, id
                """,
                (company_id,),
            )
            return [CareerOpening.model_validate(row) for row in cursor.fetchall()]

    def create(self, company_id: UUID, body: CareerOpeningFields) -> CareerOpening:
        opening_id = uuid4()
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                INSERT INTO career_openings
                    (id, company_id, title, location, employment_type, description, positions, is_open)
                VALUES (%(id)s, %(company_id)s, %(title)s, %(location)s, %(employment_type)s,
                        %(description)s, %(positions)s, %(is_open)s)
                RETURNING id, title, location, employment_type, description,
                          positions, is_open, application_form, updated_at
                """,
                {"id": opening_id, "company_id": company_id, **body.model_dump()},
            )
            return CareerOpening.model_validate(cursor.fetchone())

    def update(
        self, company_id: UUID, opening_id: UUID, body: CareerOpeningFields
    ) -> CareerOpening | None:
        with (
            database_pool.connection(timeout=3) as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            cursor.execute(
                """
                UPDATE career_openings
                SET title = %(title)s, location = %(location)s,
                    employment_type = %(employment_type)s, description = %(description)s,
                    positions = %(positions)s, is_open = %(is_open)s, updated_at = clock_timestamp()
                WHERE company_id = %(company_id)s AND id = %(id)s AND deleted_at IS NULL
                RETURNING id, title, location, employment_type, description,
                          positions, is_open, application_form, updated_at
                """,
                {"id": opening_id, "company_id": company_id, **body.model_dump()},
            )
            row = cursor.fetchone()
            return CareerOpening.model_validate(row) if row else None

    def delete(self, company_id: UUID, opening_id: UUID) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE career_openings
                SET is_open = FALSE, deleted_at = clock_timestamp(), updated_at = clock_timestamp()
                WHERE company_id = %s AND id = %s AND deleted_at IS NULL
                """,
                (company_id, opening_id),
            )
            return cursor.rowcount == 1
