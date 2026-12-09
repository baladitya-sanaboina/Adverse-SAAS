"""Read-only client delivery and publication summary."""

from datetime import date
from uuid import UUID

from app.database.connectivity import database_pool
from app.schemas.production import ClientWeeklyVideo


class ClientDeliveryRepository:
    def weekly(
        self, company_id: UUID, client_id: UUID, zone: str, start: date, end: date
    ) -> tuple[list[ClientWeeklyVideo], int]:
        params = {
            "company": company_id,
            "client": client_id,
            "zone": zone,
            "start": start,
            "end": end,
        }
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                WITH delivered AS (
                  SELECT t.id, t.title, t.submission_url,
                    ((COALESCE(t.approved_at, t.completed_at) AT TIME ZONE 'UTC')
                      AT TIME ZONE %(zone)s)::date AS delivered_on,
                    links.instagram_post_url, links.youtube_post_url
                  FROM tasks t LEFT JOIN LATERAL (
                    SELECT e.instagram_post_url, e.youtube_post_url
                    FROM content_calendar_entries e
                    WHERE e.company_id = t.company_id AND e.client_id = t.client_id
                      AND e.task_id = t.id AND NOT e.no_post
                    ORDER BY e.updated_at DESC LIMIT 1
                  ) links ON TRUE
                  WHERE t.company_id = %(company)s AND t.client_id = %(client)s
                    AND t.status IN ('APPROVED', 'COMPLETED')
                    AND ((COALESCE(t.approved_at, t.completed_at) AT TIME ZONE 'UTC')
                          AT TIME ZONE %(zone)s)::date BETWEEN %(start)s AND %(end)s
                ), post_dates AS (
                  SELECT e.id, e.task_id, e.title, e.updated_at,
                    CASE WHEN e.posted_instagram THEN
                      ((e.instagram_posted_at AT TIME ZONE 'UTC') AT TIME ZONE %(zone)s)::date END
                      AS instagram_date,
                    CASE WHEN e.posted_youtube THEN
                      ((e.youtube_posted_at AT TIME ZONE 'UTC') AT TIME ZONE %(zone)s)::date END
                      AS youtube_date,
                    e.instagram_post_url, e.youtube_post_url
                  FROM content_calendar_entries e
                  WHERE e.company_id = %(company)s AND e.client_id = %(client)s AND NOT e.no_post
                ), published AS (
                  SELECT DISTINCT ON (COALESCE(task_id, id)) id, task_id, title,
                    LEAST(
                      CASE WHEN instagram_date BETWEEN %(start)s AND %(end)s THEN instagram_date END,
                      CASE WHEN youtube_date BETWEEN %(start)s AND %(end)s THEN youtube_date END
                    ) AS published_on,
                    instagram_post_url, youtube_post_url
                  FROM post_dates
                  WHERE instagram_date BETWEEN %(start)s AND %(end)s
                     OR youtube_date BETWEEN %(start)s AND %(end)s
                  ORDER BY COALESCE(task_id, id), updated_at DESC
                )
                SELECT COALESCE(d.id, p.task_id, p.id), COALESCE(d.title, p.title),
                  d.delivered_on, p.published_on,
                  NULLIF(COALESCE(d.submission_url, current_cut.submission_url), 'N/A'),
                  COALESCE(NULLIF(p.instagram_post_url, ''), NULLIF(d.instagram_post_url, '')),
                  COALESCE(NULLIF(p.youtube_post_url, ''), NULLIF(d.youtube_post_url, ''))
                FROM delivered d FULL JOIN published p ON p.task_id = d.id
                LEFT JOIN tasks current_cut ON current_cut.id = p.task_id
                  AND current_cut.company_id = %(company)s AND current_cut.client_id = %(client)s
                  AND current_cut.status IN ('APPROVED', 'COMPLETED')
                ORDER BY GREATEST(d.delivered_on, p.published_on) DESC, 2
                """,
                params,
            )
            items = [
                ClientWeeklyVideo(
                    id=row[0],
                    title=row[1],
                    delivered_on=row[2],
                    published_on=row[3],
                    video_url=row[4],
                    instagram_post_url=row[5],
                    youtube_post_url=row[6],
                )
                for row in cursor.fetchall()
            ]
            cursor.execute(
                "SELECT COUNT(*) FROM tasks WHERE company_id = %s AND client_id = %s "
                "AND status = 'SUBMITTED'",
                (company_id, client_id),
            )
            row = cursor.fetchone()
            return items, int(row[0]) if row else 0
