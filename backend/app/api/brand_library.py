"""Internal client brand libraries and private asset downloads."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.responses import FileResponse

from app.middleware.authentication import AuthenticatedContext
from app.schemas.authentication import AuthContext
from app.schemas.brand_library import (
    BrandAsset,
    BrandAssetKind,
    BrandAssetWrite,
    BrandLibrary,
    BrandLibraryClients,
)
from app.schemas.registration import ErrorResponse
from app.services.brand_library_service import brand_library_service

admin_router = APIRouter(prefix="/company/brand-library", tags=["brand-library"])
staff_router = APIRouter(prefix="/workspace/brand-library", tags=["brand-library"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "Brand Library access is required."},
    404: {"model": ErrorResponse, "description": "The library or asset was not found."},
    413: {"model": ErrorResponse, "description": "The file is too large."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}


def _metadata(
    name: Annotated[str, Form(min_length=1, max_length=160)],
    kind: Annotated[BrandAssetKind, Form()],
    notes: Annotated[str, Form(max_length=4000)] = "",
    license_expires_on: Annotated[date | None, Form()] = None,
    url: Annotated[str | None, Form(max_length=2000)] = None,
) -> BrandAssetWrite:
    return BrandAssetWrite(
        name=name, kind=kind, notes=notes, license_expires_on=license_expires_on, url=url
    )


AssetMetadata = Annotated[BrandAssetWrite, Depends(_metadata)]


def _download(
    context: AuthContext, client_id: UUID, asset_id: UUID, *, staff: bool
) -> FileResponse:
    path, name = brand_library_service.file(context, client_id, asset_id, staff=staff)
    return FileResponse(
        path,
        filename=name,
        media_type="application/octet-stream",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


def _profile_photo(
    context: AuthContext, client_id: UUID, *, staff: bool, download: bool
) -> FileResponse:
    path, mime, filename = brand_library_service.profile_photo(context, client_id, staff=staff)
    return FileResponse(
        path,
        filename=filename,
        media_type=mime,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@admin_router.get("", response_model=BrandLibraryClients, responses=ERRORS)
def admin_clients(context: AuthenticatedContext) -> BrandLibraryClients:
    return brand_library_service.list_clients(context, staff=False)


@staff_router.get("", response_model=BrandLibraryClients, responses=ERRORS)
def staff_clients(context: AuthenticatedContext) -> BrandLibraryClients:
    return brand_library_service.list_clients(context, staff=True)


@admin_router.get("/{client_id}", response_model=BrandLibrary, responses=ERRORS)
def admin_library(client_id: UUID, context: AuthenticatedContext) -> BrandLibrary:
    return brand_library_service.get(context, client_id, staff=False)


@staff_router.get("/{client_id}", response_model=BrandLibrary, responses=ERRORS)
def staff_library(client_id: UUID, context: AuthenticatedContext) -> BrandLibrary:
    return brand_library_service.get(context, client_id, staff=True)


@admin_router.get("/{client_id}/profile-photo", responses=ERRORS)
def admin_profile_photo(
    client_id: UUID, context: AuthenticatedContext, download: bool = False
) -> FileResponse:
    return _profile_photo(context, client_id, staff=False, download=download)


@staff_router.get("/{client_id}/profile-photo", responses=ERRORS)
def staff_profile_photo(
    client_id: UUID, context: AuthenticatedContext, download: bool = False
) -> FileResponse:
    return _profile_photo(context, client_id, staff=True, download=download)


@admin_router.post(
    "/{client_id}/assets", status_code=201, response_model=BrandAsset, responses=ERRORS
)
def create_asset(
    client_id: UUID,
    context: AuthenticatedContext,
    data: AssetMetadata,
    file: UploadFile | None = File(None),
) -> BrandAsset:
    return brand_library_service.create(context, client_id, data, file)


@admin_router.patch("/{client_id}/assets/{asset_id}", response_model=BrandAsset, responses=ERRORS)
def update_asset(
    client_id: UUID,
    asset_id: UUID,
    context: AuthenticatedContext,
    data: AssetMetadata,
    file: UploadFile | None = File(None),
) -> BrandAsset:
    return brand_library_service.update(context, client_id, asset_id, data, file)


@admin_router.delete("/{client_id}/assets/{asset_id}", status_code=204, responses=ERRORS)
def delete_asset(client_id: UUID, asset_id: UUID, context: AuthenticatedContext) -> Response:
    brand_library_service.delete(context, client_id, asset_id)
    return Response(status_code=204)


@admin_router.get("/{client_id}/assets/{asset_id}/file", responses=ERRORS)
def admin_download(client_id: UUID, asset_id: UUID, context: AuthenticatedContext) -> FileResponse:
    return _download(context, client_id, asset_id, staff=False)


@staff_router.get("/{client_id}/assets/{asset_id}/file", responses=ERRORS)
def staff_download(client_id: UUID, asset_id: UUID, context: AuthenticatedContext) -> FileResponse:
    return _download(context, client_id, asset_id, staff=True)
