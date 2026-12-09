"""Company admins manage brand assets, with scoped staff read access."""

import logging
import re
from pathlib import Path
from uuid import UUID

from fastapi import UploadFile
from pydantic import HttpUrl, TypeAdapter, ValidationError

from app.repositories.brand_library_repository import (
    BrandLibraryClientRecord,
    BrandLibraryRepository,
)
from app.schemas.authentication import AuthContext
from app.schemas.brand_library import (
    BrandAsset,
    BrandAssetWrite,
    BrandLibrary,
    BrandLibraryClient,
    BrandLibraryClients,
)
from app.services.authentication_service import AuthenticationError
from app.services.client_access_service import WORKER_ROLES
from app.services.permission_service import validate_user_action_access
from app.services.profile_service import ALLOWED_IMAGE_TYPES, PROFILE_IMAGE_DIRECTORY
from app.services.task_file_storage import TaskFileStorage, clean_file_name

logger = logging.getLogger(__name__)
_HTTP_URL = TypeAdapter(HttpUrl)
_PROFILE_IMAGE_TYPES = {extension: mime for mime, extension in ALLOWED_IMAGE_TYPES.items()}
_PROFILE_IMAGE_PREFIX = "/storage/profile-images/"


def _not_found() -> AuthenticationError:
    return AuthenticationError(404, "BRAND_ASSET_NOT_FOUND", "The brand asset was not found.")


class BrandLibraryService:
    def __init__(
        self,
        repository: BrandLibraryRepository | None = None,
        storage: TaskFileStorage | None = None,
        profile_images: Path | None = None,
    ) -> None:
        self.repository = repository or BrandLibraryRepository()
        self.storage = storage or TaskFileStorage(Path("private-storage/brand-library"))
        self.profile_images = (profile_images or PROFILE_IMAGE_DIRECTORY).resolve()

    @staticmethod
    def _admin(context: AuthContext, action: str) -> UUID:
        if context.role != "COMPANY_ADMIN" or context.company_id is None:
            raise AuthenticationError(
                403, "COMPANY_ADMIN_REQUIRED", "Company Admin access is required."
            )
        if not validate_user_action_access(str(context.user_id), context.role, "CLIENTS", action):
            raise AuthenticationError(
                403,
                f"CLIENTS_{action}_REQUIRED",
                f"Clients {action.lower()} permission is required.",
            )
        return context.company_id

    @classmethod
    def _scope(cls, context: AuthContext, staff: bool) -> tuple[UUID, UUID | None]:
        if not staff:
            return cls._admin(context, "VIEW"), None
        if context.role not in WORKER_ROLES or context.company_id is None:
            raise AuthenticationError(
                403, "TEAM_MEMBER_REQUIRED", "Team member access is required."
            )
        return context.company_id, context.user_id

    def list_clients(self, context: AuthContext, *, staff: bool) -> BrandLibraryClients:
        company_id, worker_id = self._scope(context, staff)
        return BrandLibraryClients(
            items=[
                self._client_summary(client)
                for client in self.repository.clients(company_id, worker_id)
            ]
        )

    def get(self, context: AuthContext, client_id: UUID, *, staff: bool) -> BrandLibrary:
        company_id, worker_id = self._scope(context, staff)
        client = self.repository.client(company_id, client_id, worker_id)
        if client is None:
            raise AuthenticationError(
                404, "BRAND_LIBRARY_NOT_FOUND", "This brand library was not found."
            )
        return BrandLibrary(
            client=self._client_summary(client),
            items=self.repository.assets(company_id, client_id, worker_id),
        )

    def _profile_photo_path(self, client: BrandLibraryClientRecord) -> Path | None:
        url = client.profile_image_url
        if client.user_id is None or url is None or not url.startswith(_PROFILE_IMAGE_PREFIX):
            return None
        filename = url[len(_PROFILE_IMAGE_PREFIX) :]
        if not re.fullmatch(rf"{client.user_id}-[0-9a-f]{{32}}\.(jpg|png|webp)", filename):
            return None
        path = self.profile_images / filename
        return path if not path.is_symlink() and path.is_file() else None

    def _client_summary(self, client: BrandLibraryClientRecord) -> BrandLibraryClient:
        return BrandLibraryClient(
            id=client.id,
            name=client.name,
            code=client.code,
            has_profile_photo=self._profile_photo_path(client) is not None,
        )

    def profile_photo(
        self, context: AuthContext, client_id: UUID, *, staff: bool
    ) -> tuple[Path, str, str]:
        company_id, worker_id = self._scope(context, staff)
        client = self.repository.client(company_id, client_id, worker_id)
        path = self._profile_photo_path(client) if client else None
        if client is None or path is None:
            raise AuthenticationError(
                404, "PROFILE_PHOTO_NOT_FOUND", "The client profile photo was not found."
            )
        filename = clean_file_name(client.name)[:160]
        return path, _PROFILE_IMAGE_TYPES[path.suffix], f"{filename}-profile-photo{path.suffix}"

    @staticmethod
    def _validate(
        data: BrandAssetWrite, upload: UploadFile | None, *, create: bool
    ) -> BrandAssetWrite:
        name = data.name.strip()
        url = (data.url or "").strip() or None
        if not name:
            raise AuthenticationError(
                422, "BRAND_ASSET_NAME_REQUIRED", "Enter a name for this asset."
            )
        if (url is not None and upload is not None) or (create and url is None and upload is None):
            raise AuthenticationError(
                422, "BRAND_ASSET_SOURCE_REQUIRED", "Choose one file or link."
            )
        if url is not None:
            try:
                parsed = _HTTP_URL.validate_python(url)
                url = str(parsed)
                if parsed.username is not None or parsed.password is not None or len(url) > 2000:
                    raise ValueError("Invalid asset link.")
            except (ValidationError, ValueError) as error:
                raise AuthenticationError(
                    422, "BRAND_ASSET_LINK_INVALID", "Enter a valid HTTP or HTTPS link."
                ) from error
        return data.model_copy(update={"name": name, "notes": data.notes.strip(), "url": url})

    def _clean(self, path: str | None) -> None:
        if path:
            try:
                self.storage.delete(path)
            except OSError:
                logger.warning("Could not remove a brand asset file", exc_info=True)

    def create(
        self,
        context: AuthContext,
        client_id: UUID,
        data: BrandAssetWrite,
        upload: UploadFile | None,
    ) -> BrandAsset:
        company_id = self._admin(context, "CREATE")
        if self.repository.client(company_id, client_id, None) is None:
            raise AuthenticationError(
                404, "BRAND_LIBRARY_NOT_FOUND", "This brand library was not found."
            )
        data = self._validate(data, upload, create=True)
        file = self.storage.save(company_id, client_id, upload) if upload is not None else None
        try:
            asset = self.repository.create(company_id, client_id, data, file)
            if asset is None:
                raise AuthenticationError(
                    404, "BRAND_LIBRARY_NOT_FOUND", "This brand library was not found."
                )
        except BaseException:
            self._clean(file.storage_path if file else None)
            raise
        return asset

    def update(
        self,
        context: AuthContext,
        client_id: UUID,
        asset_id: UUID,
        data: BrandAssetWrite,
        upload: UploadFile | None,
    ) -> BrandAsset:
        company_id = self._admin(context, "EDIT")
        data = self._validate(data, upload, create=False)
        file = self.storage.save(company_id, client_id, upload) if upload is not None else None
        try:
            updated = self.repository.update(company_id, client_id, asset_id, data, file)
            if updated is None:
                raise _not_found()
        except BaseException:
            self._clean(file.storage_path if file else None)
            raise
        asset, replaced_path = updated
        self._clean(replaced_path)
        return asset

    def delete(self, context: AuthContext, client_id: UUID, asset_id: UUID) -> None:
        company_id = self._admin(context, "DELETE")
        record = self.repository.delete(company_id, client_id, asset_id)
        if record is None:
            raise _not_found()
        self._clean(record.storage_path)

    def file(
        self, context: AuthContext, client_id: UUID, asset_id: UUID, *, staff: bool
    ) -> tuple[Path, str]:
        company_id, worker_id = self._scope(context, staff)
        record = self.repository.file(company_id, client_id, asset_id, worker_id)
        if record is None or record.storage_path is None or record.asset.file_name is None:
            raise _not_found()
        return self.storage.path_for(record.storage_path), record.asset.file_name


brand_library_service = BrandLibraryService()
