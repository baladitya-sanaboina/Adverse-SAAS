"""Profile photos for people shown in lists (owner request 2026-12-05: a person's photo
shows in every place they appear, not only their first letter)."""

from collections.abc import Iterable
from uuid import UUID

from app.database.connectivity import database_pool


def profile_images(company_id: UUID, user_ids: Iterable[UUID | None]) -> dict[UUID, str]:
    """Photo path per user of this company, for those who have one."""
    ids = list({user_id for user_id in user_ids if user_id is not None})
    if not ids:
        return {}
    with database_pool.connection(timeout=2) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, profile_image_url FROM users "
                "WHERE company_id=%s AND id = ANY(%s) AND profile_image_url IS NOT NULL",
                (company_id, ids),
            )
            return {row[0]: row[1] for row in cursor.fetchall()}
