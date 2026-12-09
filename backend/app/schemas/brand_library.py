"""Public shapes for the internal client brand library."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.production import NamedRef

BrandAssetKind = Literal["LOGO", "FONT", "GUIDELINES", "REFERENCE_VIDEO", "LICENSED_AUDIO", "OTHER"]


class BrandAssetWrite(BaseModel):
    name: str
    kind: BrandAssetKind
    notes: str
    license_expires_on: date | None
    url: str | None


class BrandAsset(BrandAssetWrite):
    id: UUID
    file_name: str | None
    size_bytes: int | None
    updated_at: datetime


class BrandLibraryClient(NamedRef):
    has_profile_photo: bool = False


class BrandLibraryClients(BaseModel):
    items: list[BrandLibraryClient]


class BrandLibrary(BaseModel):
    client: BrandLibraryClient
    items: list[BrandAsset]
