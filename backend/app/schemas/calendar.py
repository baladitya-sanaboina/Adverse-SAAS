"""Content calendar shapes (Phase 13)."""

from datetime import date, datetime
from typing import Literal, Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.schemas.production import NamedRef, TaskPriority
from app.services.production_rules import TaskStatus


def _strip(value: str) -> str:
    return value.strip()


def _check_url(value: str) -> str:
    """A web link. "docs.google.com/..." gets https:// added; plain words are refused clearly."""
    value = value.strip()
    if not value or value.lower().startswith(("http://", "https://")):
        return value
    host = value.split("/", 1)[0]
    if " " not in value and "." in host and not host.startswith(".") and not host.endswith("."):
        return f"https://{value}"
    raise ValueError(
        "Links must be web addresses, like https://docs.google.com/… (not plain text)."
    )


class CalendarTaskRef(BaseModel):
    id: UUID
    code: str
    title: str
    status: TaskStatus
    # The finished video's link, or "N/A", given when the task was submitted (2026-12-02).
    delivered_url: str | None = None


class CalendarScriptRef(BaseModel):
    file_name: str
    size_bytes: int


class CalendarEntryResponse(BaseModel):
    id: UUID
    client: NamedRef
    entry_date: date
    title: str
    reference_url: str
    script_url: str
    video_url: str = ""
    pdf_url: str
    notes: str
    no_post: bool
    recorded: bool
    script_ready: bool
    posted_instagram: bool
    posted_youtube: bool
    caption: str = ""
    thumbnail_url: str = ""
    instagram_post_url: str = ""
    youtube_post_url: str = ""
    # Ticks itself when the linked task is approved; the admin can also tick it by hand.
    edited: bool
    edited_manual: bool
    script: CalendarScriptRef | None
    task: CalendarTaskRef | None
    service: NamedRef | None = None  # Reel, Carousel, ... (owner request 2026-11-20)
    # Added by a manager or employee, shown in another colour (owner request 2026-11-26).
    added_by_team: bool = False
    created_by_name: str
    created_at: datetime
    updated_at: datetime


class CalendarServiceOption(BaseModel):
    id: UUID
    name: str
    code: str


class CalendarListResponse(BaseModel):
    items: list[CalendarEntryResponse]


class CalendarEntryCreate(BaseModel):
    """A new entry. `client_id` is required from the admin and refused from a client."""

    model_config = ConfigDict(extra="forbid")

    client_id: UUID | None = None
    entry_date: date
    title: str = Field(min_length=1, max_length=200)
    reference_url: str = Field(default="", max_length=1000)
    script_url: str = Field(default="", max_length=1000)
    video_url: str = Field(default="", max_length=1000)
    pdf_url: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=2000)
    no_post: bool = False
    recorded: StrictBool | None = None
    # The priority of the task this entry opens (owner request 2026-11-19); empty = from the date.
    priority: TaskPriority | None = None
    # The service of the video (owner request 2026-11-20): required unless it is a no-post day.
    service_id: UUID | None = None

    _strip_text = field_validator("title", "notes")(_strip)
    _url = field_validator("reference_url", "script_url", "video_url", "pdf_url")(_check_url)

    @model_validator(mode="after")
    def check_title(self) -> Self:
        if not self.title:
            raise ValueError("Title cannot be blank.")
        if not self.no_post and self.service_id is None:
            raise ValueError("Choose the service: Reel, Carousel, Thumbnail...")
        if not self.no_post and self.recorded is None:
            raise ValueError("Choose whether the video has been recorded.")
        return self


class CalendarEntryUpdate(BaseModel):
    """Send only the fields that change. `edited_manual` is for the admin only."""

    model_config = ConfigDict(extra="forbid")

    entry_date: date | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    reference_url: str | None = Field(default=None, max_length=1000)
    script_url: str | None = Field(default=None, max_length=1000)
    video_url: str | None = Field(default=None, max_length=1000)
    pdf_url: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    no_post: bool | None = None
    recorded: bool | None = None
    script_ready: bool | None = None
    posted_instagram: bool | None = None
    posted_youtube: bool | None = None
    caption: str | None = Field(default=None, max_length=2200)
    thumbnail_url: str | None = Field(default=None, max_length=1000)
    instagram_post_url: str | None = Field(default=None, max_length=1000)
    youtube_post_url: str | None = Field(default=None, max_length=1000)
    edited_manual: bool | None = None
    service_id: UUID | None = None

    @field_validator("title", "notes")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("reference_url", "script_url", "video_url", "pdf_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        return _check_url(value) if value is not None else None

    @field_validator("thumbnail_url", "instagram_post_url", "youtube_post_url")
    @classmethod
    def publishing_url(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None or not value.strip():
            return value.strip() if value is not None else None
        url = _check_url(value)
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (
            parts.scheme not in ("http", "https")
            or not host
            or parts.username is not None
            or any(char.isspace() for char in url)
        ):
            raise ValueError("Enter a valid web address.")
        platforms: dict[str, tuple[str, ...]] = {
            "instagram_post_url": ("instagram.com", "instagr.am"),
            "youtube_post_url": ("youtube.com", "youtu.be"),
        }
        allowed = platforms.get(info.field_name or "", ())
        if allowed and not any(host == domain or host.endswith("." + domain) for domain in allowed):
            raise ValueError("Use a link from the corresponding publishing platform.")
        return url

    @model_validator(mode="after")
    def check_title(self) -> Self:
        if self.title is not None and not self.title:
            raise ValueError("Title cannot be blank.")
        return self


class CalendarPlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_date: date
    title: str = Field(min_length=1, max_length=200)
    recorded: StrictBool

    _strip_title = field_validator("title")(_strip)


class CalendarPlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    client_id: UUID | None = None
    service_id: UUID
    assignee_user_id: UUID | None = None
    items: list[CalendarPlanItem] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check_items(self) -> Self:
        seen: set[tuple[date, str]] = set()
        for item in self.items:
            key = (item.entry_date, item.title.casefold())
            if not item.title:
                raise ValueError("Every video needs a title.")
            if key in seen:
                raise ValueError("A video title appears more than once on the same date.")
            seen.add(key)
        return self


class CalendarPlanResponse(BaseModel):
    count: int


class CalendarTaskLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID | None


class CalendarRecordingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_ids: set[UUID] = Field(min_length=1)
    recorded: StrictBool


class StaffCalendarTask(BaseModel):
    id: UUID
    code: str
    title: str
    status: TaskStatus
    due_date: date
    client_name: str
    my_role: Literal["ASSIGNEE", "MONITOR"]


class StaffCalendarResponse(BaseModel):
    """A manager's or employee's calendar: their tasks and the content plan behind them."""

    tasks: list[StaffCalendarTask]
    entries: list[CalendarEntryResponse]
