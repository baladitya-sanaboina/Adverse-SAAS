"""Delete expired chat media and review voice notes from private storage."""

import logging
from datetime import datetime, timedelta, timezone

from app.database.connectivity import database_pool
from app.services.task_file_storage import TaskFileStorage

logger = logging.getLogger(__name__)
RETENTION = timedelta(days=7)
BATCH_SIZE = 200


def expires_at(created_at: datetime) -> datetime:
    # The database stores naive UTC timestamps.
    return (
        created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    ) + RETENTION


def _purge(storage: TaskFileStorage, select: str, mark: str, cutoff: datetime) -> None:
    while True:
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            cursor.execute(select, (cutoff, BATCH_SIZE))
            deleted = 0
            for file_id, path in cursor.fetchall():
                try:
                    storage.delete(path)
                except OSError:
                    logger.warning("Could not delete expired media %s", file_id, exc_info=True)
                    continue
                cursor.execute(mark, (file_id,))
                deleted += 1
        if deleted < BATCH_SIZE:
            return


def purge_expired_media(now: datetime | None = None) -> None:
    from app.services.chat_service import chat_service
    from app.services.task_service import task_service

    now = now or datetime.now(timezone.utc)
    utc = now.astimezone(timezone.utc) if now.tzinfo else now
    cutoff = (utc - RETENTION).replace(tzinfo=None)
    # Hold a row lock through unlinking and allow a missing file on retry after a crash.
    _purge(
        chat_service.storage,
        """
        SELECT id, storage_path FROM chat_attachments
        WHERE created_at <= %s AND storage_path <> ''
          AND (LOWER(mime_type) LIKE 'image/%%' OR LOWER(mime_type) LIKE 'audio/%%')
        ORDER BY created_at LIMIT %s FOR UPDATE SKIP LOCKED
        """,
        "UPDATE chat_attachments SET storage_path = '' WHERE id = %s",
        cutoff,
    )
    _purge(
        task_service.storage,
        """
        SELECT id, voice_path FROM task_change_requests
        WHERE created_at <= %s AND voice_path IS NOT NULL AND voice_path <> ''
        ORDER BY created_at LIMIT %s FOR UPDATE SKIP LOCKED
        """,
        "UPDATE task_change_requests SET voice_path = '' WHERE id = %s",
        cutoff,
    )
