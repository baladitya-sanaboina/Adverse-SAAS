import re
from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    UUID4,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

VideoType = Literal[
    "Reels / Shorts",
    "YouTube videos",
    "Ads & promos",
    "Corporate videos",
    "Product videos",
    "Podcasts",
    "Wedding / events",
    "Explainers",
]
EditingTool = Literal[
    "Premiere Pro",
    "After Effects",
    "DaVinci Resolve",
    "Final Cut Pro",
    "CapCut",
    "Filmora",
    "Photoshop",
    "Canva",
]
ExtraSkill = Literal[
    "Motion graphics",
    "Color grading",
    "Sound design",
    "Subtitles / captions",
    "Thumbnail design",
    "Script / storyboard",
    "Shooting",
    "Voiceover editing",
]
ExperienceLevel = Literal[
    "Beginner (under 1 year)",
    "Intermediate (1–3 years)",
    "Advanced (3–5 years)",
    "Expert (5+ years)",
]
StartAvailability = Literal[
    "Immediately",
    "Within 1 week",
    "Within 2–4 weeks",
    "More than a month",
]
Turnaround = Literal["Within 24 hours", "1–2 days", "3–5 days", "Over 5 days"]
SetupFilter = Literal["Yes", "No", "Unanswered"]
MAX_SALARY_AMOUNT = 2_147_483_647


class ApplicationContact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=8, max_length=48, pattern=r"^\+?[0-9\s()\-.]+$")
    city: str = Field(min_length=3, max_length=160)

    @field_validator("name", "city")
    @classmethod
    def valid_contact_text(cls, value: str) -> str:
        return valid_text(value)

    @field_validator("phone")
    @classmethod
    def phone_digit_count(cls, value: str) -> str:
        if not 8 <= len(re.sub(r"[^0-9]", "", value)) <= 15:
            raise ValueError("Enter a valid phone number with 8 to 15 digits.")
        return value


def valid_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Please remove null characters from the answer.")
    return value


def valid_sample_url(value: str) -> str:
    if value:
        try:
            url = HttpUrl(value)
            if not url.host or "." not in url.host or any(char.isspace() for char in value):
                raise ValueError
        except ValueError as error:
            raise ValueError(
                "Enter a full portfolio link starting with https:// or http://."
            ) from error
    return value


class VideoEditorAnswers(ApplicationContact):
    office: Literal["Yes"]
    lang: str = Field(default="", max_length=240)
    types: list[VideoType] = Field(min_length=1, max_length=8)
    tools: list[EditingTool] = Field(min_length=1, max_length=8)
    extras: list[ExtraSkill] = Field(default_factory=list, max_length=8)
    level: ExperienceLevel
    port: str = Field(min_length=1, max_length=2083)
    port2: str = Field(default="", max_length=2083)
    exp: str = Field(default="", max_length=6000)
    type: Literal["Full-time"]
    start: StartAvailability
    rate: str = Field(min_length=1, max_length=160, pattern=r"[0-9]")
    turn: Turnaround
    setup: Literal["Yes", "No", ""] = ""
    more: str = Field(default="", max_length=6000)

    @field_validator("lang", "exp", "rate", "more")
    @classmethod
    def valid_editor_text(cls, value: str) -> str:
        return valid_text(value)

    @field_validator("port", "port2")
    @classmethod
    def valid_work_sample(cls, value: str) -> str:
        return valid_sample_url(valid_text(value))

    @field_validator("types", "tools", "extras")
    @classmethod
    def unique_choices(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class VideoEditorSubmission(VideoEditorAnswers):
    submission_id: UUID4


class CareerApplicationAnswers(ApplicationContact):
    portfolio_url: str = Field(default="", max_length=2083)
    message: str = Field(default="", max_length=6000)

    @field_validator("portfolio_url")
    @classmethod
    def valid_portfolio_url(cls, value: str) -> str:
        return valid_sample_url(valid_text(value))

    @field_validator("message")
    @classmethod
    def valid_message(cls, value: str) -> str:
        return valid_text(value)


class CareerApplicationSubmission(CareerApplicationAnswers):
    submission_id: UUID4


class ApplicationReceipt(BaseModel):
    reference: str
    submitted_at: datetime


ApplicationStage = Literal["NEW", "SHORTLISTED", "INTERVIEW", "HIRED", "REJECTED"]


class ApplicationStageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: ApplicationStage
    expected_stage: ApplicationStage


class ApplicationRecord(ApplicationReceipt):
    id: UUID
    opening_id: UUID
    opening_title: str
    stage: ApplicationStage = "NEW"
    stage_changed_at: datetime | None = None


class VideoEditorApplication(VideoEditorAnswers, ApplicationRecord):
    application_form: Literal["video_editor"] = "video_editor"
    salary_amount: int | None


class CareerApplication(CareerApplicationAnswers, ApplicationRecord):
    application_form: Literal["standard"] = "standard"


HiringApplication = VideoEditorApplication | CareerApplication


class ApplicationFilters(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    search: str = Field(default="", max_length=160)
    opening_id: UUID | None = None
    stage: ApplicationStage | None = None
    level: ExperienceLevel | None = None
    start: StartAvailability | None = None
    turn: Turnaround | None = None
    setup: SetupFilter | None = None
    tool: EditingTool | None = None
    video_type: VideoType | None = None
    extra: ExtraSkill | None = None
    city: str = Field(default="", max_length=160)
    lang: str = Field(default="", max_length=240)
    salary_min: int | None = Field(default=None, ge=0, le=MAX_SALARY_AMOUNT)
    salary_max: int | None = Field(default=None, ge=0, le=MAX_SALARY_AMOUNT)
    date_from: date | None = None
    date_to: date | None = None
    sort: Literal["newest", "oldest"] = "newest"
    page: int = Field(default=1, ge=1, le=2_147_483_647)
    page_size: int = Field(default=25, ge=1, le=100)

    @model_validator(mode="after")
    def valid_ranges(self) -> Self:
        if (
            self.date_from is not None
            and self.date_to is not None
            and self.date_from > self.date_to
        ):
            raise ValueError("The start date must be on or before the end date.")
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("The minimum salary must be at or below the maximum salary.")
        return self


class ApplicationList(BaseModel):
    items: list[HiringApplication]
    total: int
    page: int
    page_size: int
