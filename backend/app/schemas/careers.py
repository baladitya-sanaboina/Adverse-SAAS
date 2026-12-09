from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ApplicationForm = Literal["standard", "video_editor"]


class CareerOpeningFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=160)
    location: str = Field(min_length=2, max_length=160)
    employment_type: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=12000)
    positions: int = Field(ge=1, le=9999)
    is_open: bool

    @field_validator("title", "location", "employment_type", "description")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Please remove null characters.")
        return value


class CareerOpening(CareerOpeningFields):
    id: UUID
    application_form: ApplicationForm
    updated_at: datetime


class StaffCareerOpening(CareerOpening):
    application_count: int


class PublicCareerOpening(CareerOpening):
    application_endpoint: str
    application_form_url: str | None = None


class PublicCareerOpenings(BaseModel):
    items: list[PublicCareerOpening]
