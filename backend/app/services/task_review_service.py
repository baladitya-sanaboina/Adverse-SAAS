"""Approve or ask for changes on submitted work (owner decisions 2026-12-08).

The flow, agreed with the owner:
  Submitted -> the client hears straight away (mail, mailbox, WhatsApp) and may Approve
  (-> Approved) or Request changes (-> Review, "Changes requested · Round N"). The admin, and
  the task's manager, may ask for changes too; the client never sees the team's own notes.
  In Review the assignee fixes the work and resubmits (Review -> Submitted), which closes the
  round. One reminder goes to the client 30 minutes after a submission they have not answered.

Each note may carry text, where in the video ("0:42"), a voice note and a screenshot.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import UploadFile

from app.repositories.client_delivery_repository import ClientDeliveryRepository
from app.repositories.task_change_repository import NewChange, TaskChangeRepository
from app.repositories.task_repository import TaskMutation, TaskRow
from app.schemas.authentication import AuthContext
from app.schemas.production import (
    ClientReviewItem,
    ClientReviewListResponse,
    ClientWeeklyDelivery,
    NamedRef,
    PublishingHandoff,
    TaskStatusChangeRequest,
    TeamReviewItem,
    TeamReviewListResponse,
)
from app.services.authentication_service import AuthenticationError
from app.services.media_retention import expires_at
from app.services.production_rules import REVIEWABLE_STATUSES
from app.services.task_events import review_url
from app.services.task_service import TaskService, _not_found, can_approve_submission, task_service
from app.services.whatsapp_service import whatsapp_service

logger = logging.getLogger(__name__)

MAX_VOICE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024
REMINDER_MINUTES = 30


@dataclass(frozen=True)
class ChangeInput:
    body: str = ""
    video_timestamp: str | None = None
    voice: UploadFile | None = None
    voice_seconds: int | None = None
    image: UploadFile | None = None
    submission_version: int | None = None


@dataclass(frozen=True)
class ChangeFile:
    path: Path
    mime: str
    name: str


def _summary(change: ChangeInput) -> str:
    """One line for the messages: the text, where in the video, and what is attached."""
    parts = []
    if change.video_timestamp:
        parts.append(f"At {change.video_timestamp}:")
    parts.append(change.body or "(no text)")
    if change.voice is not None:
        parts.append("· Voice note attached, listen in the task.")
    if change.image is not None:
        parts.append("· Screenshot attached.")
    return " ".join(parts)


def _check_upload(upload: UploadFile | None, kind: str, limit: int) -> None:
    if upload is None:
        return
    mime = (upload.content_type or "").lower()
    if not mime.startswith(f"{kind}/"):
        label = "a voice recording" if kind == "audio" else "an image"
        raise AuthenticationError(422, "WRONG_FILE_TYPE", f"Please attach {label}.")
    size = getattr(upload, "size", None)
    if size is not None and size > limit:
        raise AuthenticationError(
            413, "FILE_TOO_LARGE", f"The file can be at most {limit // (1024 * 1024)} MB."
        )


class TaskReviewService:
    def __init__(
        self, tasks: TaskService | None = None, changes: TaskChangeRepository | None = None
    ):
        self.tasks = tasks or task_service
        self.changes = changes or TaskChangeRepository()

    # -- who may ask ------------------------------------------------------------------------

    def _client(self, context: AuthContext) -> tuple[UUID, UUID]:
        """(company id, client id) for a client login."""
        if context.role != "COMPANY_CLIENT" or context.company_id is None:
            raise AuthenticationError(403, "CLIENT_REQUIRED", "Only client accounts can do this.")
        client = self.tasks.repository.get_client_for_user(context.company_id, context.user_id)
        if client is None:
            raise AuthenticationError(
                404,
                "CLIENT_PROFILE_NOT_LINKED",
                "This login is not linked to a client profile yet. Please contact the agency.",
            )
        return context.company_id, client.id

    def _client_task(self, company_id: UUID, client_id: UUID, task_id: UUID) -> TaskRow:
        row = self.tasks.repository.get_task(company_id, task_id)
        if row is None or row.client_id != client_id:
            raise _not_found()
        return row

    def request_changes_admin(
        self, context: AuthContext, task_id: UUID, change: ChangeInput
    ) -> None:
        company_id = self.tasks._admin(context, "EDIT")
        self._request(company_id, task_id, context.user_id, "ADMIN", change)

    def request_changes_worker(
        self, context: AuthContext, task_id: UUID, change: ChangeInput
    ) -> None:
        company_id, _ = self.tasks._worker(context)
        _, role = self.tasks._load_for_worker(company_id, context.user_id, task_id)
        if role not in ("MONITOR", "CLIENT_WRITE"):
            raise AuthenticationError(
                403,
                "CHANGES_NOT_ALLOWED",
                "Only the task's manager or the Admin can ask for changes on this work.",
            )
        self._request(company_id, task_id, context.user_id, "MANAGER", change)

    def request_changes_client(
        self, context: AuthContext, task_id: UUID, change: ChangeInput
    ) -> None:
        company_id, client_id = self._client(context)
        self._client_task(company_id, client_id, task_id)
        self._request(company_id, task_id, context.user_id, "CLIENT", change)

    # -- asking for changes -----------------------------------------------------------------

    def _request(
        self, company_id: UUID, task_id: UUID, actor_id: UUID, kind: str, change: ChangeInput
    ) -> None:
        body = change.body.strip()[:5000]
        stamp = (change.video_timestamp or "").strip()[:20] or None
        # Text is always needed (owner request 2026-12-11); voice and screenshot are extras.
        if not body:
            raise AuthenticationError(422, "CHANGES_EMPTY", "Write what should change.")
        _check_upload(change.voice, "audio", MAX_VOICE_BYTES)
        _check_upload(change.image, "image", MAX_IMAGE_BYTES)
        change_id = uuid4()
        voice = image = None

        def plan(row: TaskRow) -> TaskMutation:
            if (kind == "CLIENT" or change.submission_version is not None) and (
                (change.submission_version or 0) != row.submission_version
            ):
                raise AuthenticationError(
                    409,
                    "SUBMISSION_CHANGED",
                    "A newer version is available. Refresh and review it first.",
                )
            if row.status not in REVIEWABLE_STATUSES:
                raise AuthenticationError(
                    409, "NOT_WAITING_FOR_REVIEW", "Changes can be asked only on submitted work."
                )
            # Notes added while a round is still open join it; otherwise a new round starts.
            open_round = row.status == "REVIEW" and row.changes_open
            round_number = row.change_round if open_round else row.change_round + 1
            details = NewChange(
                round=round_number,
                requested_by_id=actor_id,
                requested_by_role=kind,
                body=body,
                video_timestamp=stamp,
                voice_path=voice.storage_path if voice else None,
                voice_mime=voice.mime_type if voice else None,
                voice_seconds=change.voice_seconds,
                image_path=image.storage_path if image else None,
                image_mime=image.mime_type if image else None,
                image_name=image.file_name if image else None,
                submission_version=row.submission_version or None,
            )
            mutation = TaskMutation(
                updates={"submission_url": None},
                change_request=(change_id, details),
            )
            if not open_round:
                mutation.updates["draft_video_url"] = None
            if row.status == "SUBMITTED":
                mutation.updates["status"] = "REVIEW"
                mutation.status_change = (
                    "SUBMITTED",
                    "REVIEW",
                    f"Changes requested (round {round_number})",
                )
            return mutation

        try:
            if change.voice is not None:
                voice = self.tasks.storage.save(company_id, task_id, change.voice)
            if change.image is not None:
                image = self.tasks.storage.save(company_id, task_id, change.image)
            self.tasks._mutate(company_id, task_id, actor_id, plan)
        except BaseException:
            for stored in (voice, image):
                if stored is not None:
                    self.tasks.storage.delete(stored.storage_path)
            raise
        self.tasks.events.changes_requested(
            company_id,
            task_id,
            actor_id,
            self.changes.user_name(actor_id) or "The Admin",
            kind == "CLIENT",
            _summary(ChangeInput(body, stamp, change.voice, change.voice_seconds, change.image)),
            voice.storage_path if voice else None,
            change_id,
        )

    # -- the client approves -----------------------------------------------------------------

    def approve_client(
        self, context: AuthContext, task_id: UUID, submission_version: int | None = None
    ) -> None:
        company_id, client_id = self._client(context)
        self._approve(company_id, client_id, context.user_id, task_id, submission_version)

    def _approve(
        self,
        company_id: UUID,
        client_id: UUID,
        user_id: UUID,
        task_id: UUID,
        submission_version: int | None,
    ) -> None:
        previous: dict[str, str] = {}

        def plan(row: TaskRow) -> TaskMutation:
            if row.client_id != client_id:
                raise _not_found()
            if row.status not in REVIEWABLE_STATUSES:
                raise AuthenticationError(
                    409, "NOT_WAITING_FOR_REVIEW", "This video is not waiting for your approval."
                )
            if row.changes_open:
                # Only the Admin may approve over open changes (owner decision 2026-12-11).
                raise AuthenticationError(
                    409,
                    "CHANGES_OPEN",
                    "The team is making your changes. You will get a mail when the new version "
                    "is ready.",
                )
            previous["status"] = row.status
            request = TaskStatusChangeRequest(
                status="APPROVED",
                note="Approved by the client",
                expected_submission_version=submission_version or 0,
            )
            try:
                mutation = self.tasks._status_plan(row, "ADMIN", request)
            except AuthenticationError as error:
                if error.code == "CLIENT_PRICE_REQUIRED":
                    raise AuthenticationError(
                        409,
                        "NOT_READY_TO_APPROVE",
                        "The team is still setting this video up. Please try again later.",
                    ) from error
                raise
            self.tasks._cover_by_package(company_id, row, mutation)
            return mutation

        self.tasks._mutate(company_id, task_id, user_id, plan)
        self.tasks.events.status_changed(
            company_id, task_id, user_id, previous.get("status"), by_admin=False, by_client=True
        )

    # -- what the client sees ----------------------------------------------------------------

    def client_reviews(self, context: AuthContext) -> ClientReviewListResponse:
        company_id, client_id = self._client(context)
        items = []
        for task_id in self.changes.client_review_task_ids(company_id, client_id):
            row = self.tasks.repository.get_task(company_id, task_id)
            if (
                row is None
                or row.client_id != client_id
                or row.status not in ("SUBMITTED", "REVIEW", "APPROVED", "COMPLETED")
            ):
                continue
            assets = (
                self.tasks._assets(company_id, task_id)
                if row.status in ("APPROVED", "COMPLETED")
                else None
            )
            items.append(
                ClientReviewItem(
                    id=row.id,
                    code=row.code,
                    title=row.title,
                    service_name=row.service_name,
                    status=row.status,
                    submission_url=row.submission_url,
                    submission_version=row.submission_version,
                    submission_versions=self.tasks._submission_versions(company_id, row),
                    submitted_at=row.submitted_at,
                    change_round=row.change_round,
                    changes_open=row.changes_open,
                    can_approve=can_approve_submission(row),
                    changes=self.tasks._change_responses(row.id, client_view=True),
                    handoff=(
                        PublishingHandoff.model_validate(assets.model_dump()) if assets else None
                    ),
                )
            )
        return ClientReviewListResponse(items=items)

    # -- what the team sees (owner request 2026-12-11) -------------------------------------

    def team_reviews(self, context: AuthContext, *, admin: bool) -> TeamReviewListResponse:
        """The Reviews page: the Admin sees every review in the company, a manager or employee
        only the tasks they are assigned to or monitor. Prices never travel here."""
        if admin:
            company_id = self.tasks._admin(context, "VIEW")
            user_id = None
        else:
            company_id = self.tasks._worker(context)[0]
            user_id = context.user_id
        items = []
        for row, open_changes in self.tasks.repository.review_tasks(company_id, user_id):
            if user_id is None:
                my_role = None
            elif row.assignee_user_id == user_id:
                my_role = "ASSIGNEE"
            else:
                my_role = "MONITOR"
            items.append(
                TeamReviewItem(
                    id=row.id,
                    code=row.code,
                    title=row.title,
                    client=NamedRef(id=row.client_id, name=row.client_name, code=row.client_code),
                    service_name=row.service_name,
                    status=row.status,
                    submission_version=row.submission_version,
                    submitted_at=row.submitted_at,
                    approved_at=row.approved_at or row.completed_at,
                    change_round=row.change_round,
                    changes_open=row.changes_open,
                    open_changes=open_changes,
                    assignee=(
                        NamedRef(id=row.assignee_user_id, name=row.assignee_name or "")
                        if row.assignee_user_id
                        else None
                    ),
                    assignee_image_url=row.assignee_image_url,
                    monitor=(
                        NamedRef(id=row.monitor_user_id, name=row.monitor_name or "")
                        if row.monitor_user_id
                        else None
                    ),
                    my_role=my_role,
                    posting_date=row.due_date,
                )
            )
        return TeamReviewListResponse(items=items)

    def weekly_delivery(self, context: AuthContext, previous: bool) -> ClientWeeklyDelivery:
        company_id, client_id = self._client(context)
        zone = self.tasks.finance.company_timezone(company_id)
        today = datetime.now(ZoneInfo(zone)).date()
        start = today - timedelta(days=today.weekday() + (7 if previous else 0))
        end = start + timedelta(days=6)
        items, pending = ClientDeliveryRepository().weekly(company_id, client_id, zone, start, end)
        package = self.tasks.packages.active_on(company_id, client_id, today)
        remaining = None
        if package is not None:
            month_start = today.replace(day=1)
            month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            remaining = max(
                0,
                package.videos_included
                - self.tasks.packages.covered_in_month(package.id, zone, month_start, month_end),
            )
        return ClientWeeklyDelivery(
            start=start,
            end=end,
            delivered=sum(item.delivered_on is not None for item in items),
            published=sum(item.published_on is not None for item in items),
            pending_approvals=pending,
            package_remaining=remaining,
            items=items,
        )

    # -- voice notes and screenshots ---------------------------------------------------------

    def change_file(
        self, context: AuthContext, task_id: UUID, change_id: UUID, kind: str
    ) -> ChangeFile:
        """A voice note or screenshot, for the people who may see that note."""
        if context.role == "COMPANY_CLIENT":
            company_id, client_id = self._client(context)
            self._client_task(company_id, client_id, task_id)
        elif context.role == "COMPANY_ADMIN":
            company_id = self.tasks._admin(context, "VIEW")
        else:
            company_id, _ = self.tasks._worker(context)
            self.tasks._load_for_worker(company_id, context.user_id, task_id)
        found = self.changes.get(company_id, task_id, change_id)
        if found is None or (
            context.role == "COMPANY_CLIENT" and found.requested_by_role != "CLIENT"
        ):
            raise AuthenticationError(404, "FILE_NOT_FOUND", "The file was not found.")
        if kind == "voice" and found.voice_path is not None:
            if not found.voice_path or expires_at(found.created_at) <= datetime.now(timezone.utc):
                raise AuthenticationError(
                    410, "FILE_EXPIRED", "This voice note expired after 7 days."
                )
            return ChangeFile(
                self.tasks.storage.path_for(found.voice_path),
                found.voice_mime or "audio/webm",
                f"voice-note-round-{found.round}",
            )
        if kind == "image" and found.image_path:
            return ChangeFile(
                self.tasks.storage.path_for(found.image_path),
                found.image_mime or "image/png",
                found.image_name or "screenshot",
            )
        raise AuthenticationError(404, "FILE_NOT_FOUND", "The file was not found.")

    # -- WhatsApp buttons and the reminder ---------------------------------------------------

    def whatsapp_button(
        self, phone: str, action: str, task_id: UUID, submission_version: int | None = None
    ) -> str | None:
        """The client tapped Approve or Request changes in WhatsApp. Only the task's own
        client (matched by phone number) can act. Returns the reply to send them."""
        found = self.changes.task_for_client_phone(task_id, phone)
        if found is None:
            return None
        company_id, user_id = found
        if action == "CHANGES":
            return (
                "Please tell us what to change here. You can type, record a voice note or add "
                f"a screenshot: {review_url(task_id)}"
            )
        client = self.tasks.repository.get_client_for_user(company_id, user_id)
        if client is None:
            return None
        try:
            self._approve(company_id, client.id, user_id, task_id, submission_version)
        except AuthenticationError as error:
            if error.code == "NOT_WAITING_FOR_REVIEW":
                return "This video has already been approved or is being changed. Thank you!"
            if error.code == "SUBMISSION_CHANGED":
                return f"Open the current version before approving: {review_url(task_id)}"
            if error.code == "CHANGES_OPEN":
                return "The team is revising this video. You'll get a message when it's ready for review."
            return error.detail
        return "Thank you! Your video is approved. ✅"

    def send_review_reminders(self, skip_companies: set[UUID] | None = None) -> int:
        """The one reminder to clients who have not answered a submission for 30 minutes."""
        sent = 0
        for item in self.changes.claim_review_reminders(REMINDER_MINUTES, skip_companies or set()):
            self.tasks.events.remind_client(item.company_id, item.task_id)
            sent += 1
        return sent


task_review_service = TaskReviewService()
# The client's Approve / Request changes buttons in WhatsApp come back through Meta's webhook.
whatsapp_service.button_handler = task_review_service.whatsapp_button
