"""Tenant-scoped brand assets and client access checks."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from app.database.connectivity import database_pool
from app.schemas.brand_library import BrandAsset, BrandAssetWrite
from app.services.task_file_storage import StoredFile

_CLIENT_SCOPE = """
    FROM clients c
    WHERE c.company_id = %(company_id)s
      AND (%(client_id)s::uuid IS NULL OR c.id = %(client_id)s)
      AND (
        %(worker_id)s::uuid IS NULL OR (c.status = 'ACTIVE' AND (
          EXISTS (
            SELECT 1 FROM client_access a WHERE a.company_id = c.company_id
              AND a.client_id = c.id AND a.user_id = %(worker_id)s
          ) OR EXISTS (
            SELECT 1 FROM tasks t WHERE t.company_id = c.company_id AND t.client_id = c.id
              AND t.status IN ('ASSIGNED', 'IN_PROGRESS', 'SUBMITTED', 'REVIEW')
              AND (t.assignee_user_id = %(worker_id)s OR t.monitor_user_id = %(worker_id)s)
          )
        ))
      )
"""
_ASSET_COLUMNS = """
    id, name, kind, notes, url, license_expires_on, file_name, size_bytes, updated_at, storage_path
"""
_CLIENT_COLUMNS = """
    c.id, c.name, COALESCE(c.code, ''), c.user_id,
    (SELECT u.profile_image_url FROM users u WHERE u.id = c.user_id AND u.company_id = c.company_id)
"""


@dataclass(frozen=True)
class BrandLibraryClientRecord:
    id: UUID
    name: str
    code: str
    user_id: UUID | None
    profile_image_url: str | None


@dataclass(frozen=True)
class BrandAssetRecord:
    asset: BrandAsset
    storage_path: str | None


def _record(row: tuple[Any, ...]) -> BrandAssetRecord:
    return BrandAssetRecord(
        asset=BrandAsset(
            id=row[0],
            name=row[1],
            kind=row[2],
            notes=row[3],
            url=row[4],
            license_expires_on=row[5],
            file_name=row[6],
            size_bytes=row[7],
            updated_at=row[8],
        ),
        storage_path=row[9],
    )


def _scope(company_id: UUID, client_id: UUID | None, worker_id: UUID | None) -> dict[str, Any]:
    return {"company_id": company_id, "client_id": client_id, "worker_id": worker_id}


class BrandLibraryRepository:
    def clients(self, company_id: UUID, worker_id: UUID | None) -> list[BrandLibraryClientRecord]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_CLIENT_COLUMNS} " + _CLIENT_SCOPE + " ORDER BY c.name, c.id",
                _scope(company_id, None, worker_id),
            )
            return [BrandLibraryClientRecord(*row) for row in cursor.fetchall()]

    def client(
        self, company_id: UUID, client_id: UUID, worker_id: UUID | None
    ) -> BrandLibraryClientRecord | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_CLIENT_COLUMNS} " + _CLIENT_SCOPE,
                _scope(company_id, client_id, worker_id),
            )
            row = cursor.fetchone()
            return BrandLibraryClientRecord(*row) if row else None

    def assets(self, company_id: UUID, client_id: UUID, worker_id: UUID | None) -> list[BrandAsset]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_ASSET_COLUMNS} FROM client_brand_assets "
                "WHERE company_id = %(company_id)s AND client_id IN (SELECT c.id "
                + _CLIENT_SCOPE
                + ") ORDER BY kind, lower(name), id",
                _scope(company_id, client_id, worker_id),
            )
            return [_record(row).asset for row in cursor.fetchall()]

    def file(
        self, company_id: UUID, client_id: UUID, asset_id: UUID, worker_id: UUID | None
    ) -> BrandAssetRecord | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_ASSET_COLUMNS} FROM client_brand_assets "
                "WHERE company_id = %(company_id)s AND id = %(asset_id)s "
                "AND storage_path IS NOT NULL AND client_id IN (SELECT c.id " + _CLIENT_SCOPE + ")",
                {**_scope(company_id, client_id, worker_id), "asset_id": asset_id},
            )
            row = cursor.fetchone()
            return _record(row) if row else None

    def create(
        self, company_id: UUID, client_id: UUID, data: BrandAssetWrite, file: StoredFile | None
    ) -> BrandAsset | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO client_brand_assets (
                    id, company_id, client_id, name, kind, notes, url, license_expires_on,
                    storage_path, file_name, size_bytes, updated_at
                )
                SELECT %(id)s, c.company_id, c.id, %(name)s, %(kind)s, %(notes)s, %(url)s,
                       %(license_expires_on)s, %(storage_path)s, %(file_name)s, %(size_bytes)s, NOW()
                FROM clients c WHERE c.company_id = %(company_id)s AND c.id = %(client_id)s
                RETURNING {_ASSET_COLUMNS}
                """,
                {
                    **data.model_dump(),
                    "id": uuid4(),
                    "company_id": company_id,
                    "client_id": client_id,
                    "storage_path": file.storage_path if file else None,
                    "file_name": file.file_name if file else None,
                    "size_bytes": file.size_bytes if file else None,
                },
            )
            row = cursor.fetchone()
            return _record(row).asset if row else None

    def update(
        self,
        company_id: UUID,
        client_id: UUID,
        asset_id: UUID,
        data: BrandAssetWrite,
        file: StoredFile | None,
    ) -> tuple[BrandAsset, str | None] | None:
        scope = {"company_id": company_id, "client_id": client_id, "asset_id": asset_id}
        replace_source = file is not None or data.url is not None
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT storage_path FROM client_brand_assets WHERE company_id = %(company_id)s "
                "AND client_id = %(client_id)s AND id = %(asset_id)s FOR UPDATE",
                scope,
            )
            prior = cursor.fetchone()
            if prior is None:
                return None
            cursor.execute(
                f"""
                UPDATE client_brand_assets SET name = %(name)s, kind = %(kind)s, notes = %(notes)s,
                    license_expires_on = %(license_expires_on)s, updated_at = NOW(),
                    url = CASE WHEN %(replace_source)s THEN %(url)s ELSE url END,
                    storage_path = CASE WHEN %(replace_source)s THEN %(storage_path)s ELSE storage_path END,
                    file_name = CASE WHEN %(replace_source)s THEN %(file_name)s ELSE file_name END,
                    size_bytes = CASE WHEN %(replace_source)s THEN %(size_bytes)s ELSE size_bytes END
                WHERE company_id = %(company_id)s AND client_id = %(client_id)s AND id = %(asset_id)s
                RETURNING {_ASSET_COLUMNS}
                """,
                {
                    **scope,
                    **data.model_dump(),
                    "replace_source": replace_source,
                    "storage_path": file.storage_path if file else None,
                    "file_name": file.file_name if file else None,
                    "size_bytes": file.size_bytes if file else None,
                },
            )
            row = cursor.fetchone()
            assert row is not None
            return _record(row).asset, prior[0] if replace_source else None

    def delete(self, company_id: UUID, client_id: UUID, asset_id: UUID) -> BrandAssetRecord | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"DELETE FROM client_brand_assets WHERE company_id = %s AND client_id = %s AND id = %s "
                f"RETURNING {_ASSET_COLUMNS}",
                (company_id, client_id, asset_id),
            )
            row = cursor.fetchone()
            return _record(row) if row else None
