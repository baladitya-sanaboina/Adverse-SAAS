"""WhatsApp messages through Meta's WhatsApp Business Cloud API (owner request 2026-12-08).

Every message is first written to `whatsapp_messages` (QUEUED) and then sent by a background
loop, so a click in the app never waits on Meta, quiet hours (22:00-08:00 in the company's
timezone) only delay a message, and a failure is kept with Meta's reason. Meta's webhook then
moves it to DELIVERED / READ / FAILED.

Rules (owner decisions 2026-12-08):
- Business-started messages must use a template Meta approved (whatsapp_templates.py).
- Free-form messages (a plain reply, a voice note) are allowed only within 24 hours of the
  person's last message to us; outside that window they are skipped, never forced.
- A person who switched WhatsApp off, or has no phone number, gets nothing here (mail still
  goes). Money figures are only ever sent to that person's own number by the callers.
- WHATSAPP_DELIVERY_ENABLED=false (the dev site): only WHATSAPP_ALLOWED_RECIPIENTS get messages.
Nothing here raises to the caller: WhatsApp must never fail or undo the user's action.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import subprocess
import threading
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.settings import settings
from app.database.connectivity import database_pool
from app.services.whatsapp_templates import TEMPLATES

logger = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
FREE_FORM_WINDOW = timedelta(hours=24)
MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 120
STORAGE = Path("private-storage/whatsapp")


# -- small helpers ----------------------------------------------------------------------------


def normalize_phone(raw: str | None) -> str | None:
    """A stored phone ("+91 98765 43210", "9876543210", "09876543210") as WhatsApp wants it:
    country code and number, digits only ("919876543210"). A number without a code is India's.
    None when it cannot be a real number."""
    if not raw:
        return None
    text = raw.strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("00"):
        digits = digits[2:]
    elif not text.startswith("+"):
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            digits = f"91{digits}"
    if not 11 <= len(digits) <= 15 or digits.startswith("0"):
        return None
    return digits


def clean_param(value: object) -> str:
    """Template parameters may not hold new lines, tabs or more than 4 spaces in a row, and may
    not be empty (Meta rejects the message)."""
    text = re.sub(r"[\r\n\t]+", " · ", str(value if value is not None else ""))
    text = re.sub(r" {2,}", " ", text).strip(" ·")
    return (text[:900] + "…") if len(text) > 900 else (text or "-")


def quiet_delay(now_local: datetime, start_hour: int, end_hour: int) -> int:
    """Seconds to hold a message sent at `now_local` so it leaves after quiet hours (0 = now).
    Quiet hours wrap midnight when start > end (22 -> 8)."""
    if start_hour == end_hour:
        return 0
    hour = now_local.hour
    quiet = (
        start_hour <= hour or hour < end_hour
        if start_hour > end_hour
        else start_hour <= hour < end_hour
    )
    if not quiet:
        return 0
    release = now_local.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    if release <= now_local:
        release += timedelta(days=1)
    return int((release - now_local).total_seconds())


def verify_signature(raw_body: bytes, header: str | None) -> bool:
    """Meta signs each webhook call with the app secret (X-Hub-Signature-256: sha256=<hex>)."""
    secret = settings.whatsapp_app_secret.get_secret_value()
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


class WhatsAppApiError(Exception):
    def __init__(self, message: str, retry: bool):
        super().__init__(message)
        self.retry = retry


class GraphClient:
    """The few Graph API calls we use. Swapped for a fake in tests."""

    def _request(self, url: str, data: bytes, content_type: str) -> dict[str, Any]:
        token = settings.whatsapp_access_token.get_secret_value()
        request = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": content_type},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed host
                return dict(json.loads(response.read() or b"{}"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:600]
            try:
                info = json.loads(detail).get("error", {})
                detail = (
                    f"{info.get('code')}: {info.get('message')} "
                    f"{(info.get('error_data') or {}).get('details', '')}"
                ).strip()
            except (ValueError, AttributeError):
                pass
            # 429 and 5xx are worth another try; other 4xx (bad number, template) are not.
            raise WhatsAppApiError(detail, retry=error.code == 429 or error.code >= 500) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise WhatsAppApiError(str(error), retry=True) from error

    def _base(self) -> str:
        return f"{GRAPH}/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}"

    def send(self, body: dict[str, Any]) -> str:
        result = self._request(
            f"{self._base()}/messages", json.dumps(body).encode(), "application/json"
        )
        messages = result.get("messages") or [{}]
        return str(messages[0].get("id") or "")

    def upload_media(self, content: bytes, mime: str, filename: str) -> str:
        boundary = uuid.uuid4().hex
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\n'
            "whatsapp\r\n".encode(),
            f'--{boundary}\r\nContent-Disposition: form-data; name="type"\r\n\r\n{mime}\r\n'.encode(),
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'
            ).encode()
            + content
            + b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
        result = self._request(
            f"{self._base()}/media", b"".join(parts), f"multipart/form-data; boundary={boundary}"
        )
        return str(result.get("id") or "")


@dataclass(frozen=True)
class Recipient:
    phone: str | None
    enabled: bool


@dataclass(frozen=True)
class Claimed:
    id: UUID
    to_phone: str
    template: str
    payload: dict[str, Any]
    attempts: int
    user_id: UUID | None = None


# The handler for the client's Approve / Request changes buttons, set by the review service so
# this module does not import task code. Arguments: phone, action, task id.
ButtonHandler = Callable[[str, str, UUID, int | None], str | None]


class WhatsAppService:
    def __init__(self, client: GraphClient | None = None):
        self.client = client or GraphClient()
        self.button_handler: ButtonHandler | None = None

    # -- who and when --------------------------------------------------------------------

    def recipient(self, user_id: UUID) -> Recipient:
        """The person's WhatsApp number and switch, for messages shown to the Admin."""
        return self._recipient(user_id)

    @staticmethod
    def _recipient(user_id: UUID) -> Recipient:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT COALESCE(NULLIF(u.phone_number,''), c.phone), u.whatsapp_notifications "
                "FROM users u LEFT JOIN clients c ON c.user_id = u.id WHERE u.id = %s LIMIT 1",
                (user_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return Recipient(None, False)
        return Recipient(normalize_phone(row[0]), bool(row[1]))

    @staticmethod
    def _company_zone(company_id: UUID | None) -> ZoneInfo:
        if company_id is None:
            return ZoneInfo("Asia/Kolkata")
        try:
            with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COALESCE(NULLIF(d.timezone,''), NULLIF(c.timezone,''), 'UTC') "
                    "FROM companies c LEFT JOIN company_tenant_defaults d ON d.company_id = c.id "
                    "WHERE c.id = %s",
                    (company_id,),
                )
                row = cursor.fetchone()
            return ZoneInfo(str(row[0])) if row else ZoneInfo("UTC")
        except Exception:  # noqa: BLE001
            return ZoneInfo("UTC")

    @staticmethod
    def _allowed(phone: str) -> bool:
        if settings.whatsapp_delivery_enabled:
            return True
        allowed = {
            normalize_phone(item) for item in settings.whatsapp_allowed_recipients.split(",")
        }
        return phone in allowed

    @staticmethod
    def in_window(phone: str) -> bool:
        """True when this number wrote to us in the last 24 hours (free-form allowed)."""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM whatsapp_contacts WHERE phone = %s "
                "AND last_inbound_at > NOW() - INTERVAL '23 hours 50 minutes'",
                (phone,),
            )
            return cursor.fetchone() is not None

    # -- queueing --------------------------------------------------------------------------

    def send_template(
        self,
        company_id: UUID | None,
        template: str,
        params: Sequence[object],
        *,
        user_id: UUID | None = None,
        phone: str | None = None,
        buttons: Sequence[str] = (),
        document: tuple[bytes, str] | None = None,
        once_key: str | None = None,
    ) -> None:
        """Queue a template message to a person (their phone and On/Off switch are looked up)
        or to a number. `buttons`: payloads for the template's quick-reply buttons, in order.
        `document`: (PDF bytes, file name) for a DOCUMENT header. Never raises."""
        try:
            spec = TEMPLATES[template]
            if len(params) != spec.params:
                raise ValueError(f"{template} needs {spec.params} parameters, got {len(params)}")
            payload: dict[str, Any] = {
                "params": [clean_param(value) for value in params],
                "buttons": list(buttons)[: len(spec.quick_replies)],
            }
            if spec.header == "DOCUMENT":
                if document is None:
                    raise ValueError(f"{template} needs a document")
                payload["document"] = {"bytes": document[0], "filename": document[1]}
            self._queue(company_id, user_id, phone, template, payload, once_key)
        except Exception:  # noqa: BLE001 - never fail the caller's action
            logger.warning("WhatsApp %s could not be queued", template, exc_info=True)

    def send_text(self, phone: str, text: str, company_id: UUID | None = None) -> None:
        """A free-form reply, only inside the 24-hour window. Never raises."""
        try:
            if self.in_window(phone):
                self._queue(company_id, None, phone, "TEXT", {"text": text[:4000]}, None, now=True)
        except Exception:  # noqa: BLE001
            logger.warning("WhatsApp reply could not be queued", exc_info=True)

    def send_audio(
        self, company_id: UUID, user_id: UUID, storage_path: str, once_key: str | None = None
    ) -> bool:
        """A voice note (a task file path) as audio, only inside the 24-hour window. Returns
        whether it was queued. Never raises."""
        try:
            recipient = self._recipient(user_id)
            if not settings.whatsapp_configured or not recipient.enabled or not recipient.phone:
                return False
            if not self.in_window(recipient.phone):
                return False
            self._queue(
                company_id, user_id, None, "AUDIO", {"audio": storage_path}, once_key, now=True
            )
            return True
        except Exception:  # noqa: BLE001
            logger.warning("WhatsApp voice note could not be queued", exc_info=True)
            return False

    def _queue(
        self,
        company_id: UUID | None,
        user_id: UUID | None,
        phone: str | None,
        template: str,
        payload: dict[str, Any],
        once_key: str | None,
        now: bool = False,
    ) -> None:
        if not settings.whatsapp_configured:
            logger.debug("WhatsApp not set up; %s not sent", template)
            return
        status, error = "QUEUED", None
        to_phone = normalize_phone(phone) if phone else None
        if user_id is not None:
            recipient = self._recipient(user_id)
            to_phone = to_phone or recipient.phone
            if not recipient.enabled:
                status, error = "SKIPPED", "WhatsApp is turned off for this person"
        if to_phone is None:
            if user_id is None:
                return
            status, error, to_phone = "SKIPPED", "No phone number on file", ""
        elif status == "QUEUED" and not self._allowed(to_phone):
            status, error = "SKIPPED", "Delivery is off here (WHATSAPP_DELIVERY_ENABLED=false)"
        if status == "QUEUED" and "document" in payload:
            STORAGE.mkdir(parents=True, exist_ok=True)
            path = STORAGE / f"{uuid.uuid4().hex}.pdf"
            path.write_bytes(payload["document"]["bytes"])
            payload["document"] = {"path": str(path), "filename": payload["document"]["filename"]}
        elif "document" in payload:
            payload["document"] = {"filename": payload["document"]["filename"]}
        delay = 0
        if status == "QUEUED" and not now:
            local = datetime.now(self._company_zone(company_id))
            delay = quiet_delay(
                local, settings.whatsapp_quiet_start_hour, settings.whatsapp_quiet_end_hour
            )
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO whatsapp_messages (id, company_id, user_id, to_phone, template, payload,
                  status, error, once_key, send_after, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s,
                  NOW() + make_interval(secs => %s), NOW(), NOW())
                ON CONFLICT (once_key) DO NOTHING
                """,
                (
                    uuid.uuid4(),
                    company_id,
                    user_id,
                    to_phone,
                    template,
                    json.dumps(payload),
                    status,
                    error,
                    once_key,
                    delay,
                ),
            )
        if status == "QUEUED" and delay == 0:
            threading.Thread(target=self.release_due, name="whatsapp-send", daemon=True).start()

    # -- sending ---------------------------------------------------------------------------

    def _claim(self, limit: int) -> list[Claimed]:
        with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
            # A send that died half way (process restart) is tried again after 10 minutes.
            cursor.execute(
                "UPDATE whatsapp_messages SET status='QUEUED', updated_at=NOW() "
                "WHERE status='SENDING' AND updated_at < NOW() - INTERVAL '10 minutes' "
                "AND attempts < %s",
                (MAX_ATTEMPTS,),
            )
            cursor.execute(
                """
                UPDATE whatsapp_messages SET status='SENDING', attempts=attempts+1, updated_at=NOW()
                WHERE id IN (
                  SELECT id FROM whatsapp_messages
                  WHERE status='QUEUED' AND send_after <= NOW()
                  ORDER BY send_after LIMIT %s FOR UPDATE SKIP LOCKED)
                RETURNING id, to_phone, template, payload, attempts, user_id
                """,
                (limit,),
            )
            return [
                Claimed(row[0], row[1], row[2], dict(row[3] or {}), int(row[4]), row[5])
                for row in cursor.fetchall()
            ]

    def release_due(self, limit: int = 20) -> int:
        """Send every queued message whose time has come. Safe to run from several workers.
        Returns how many were handled."""
        if not settings.whatsapp_configured:
            return 0
        try:
            claimed = self._claim(limit)
        except Exception:  # noqa: BLE001
            logger.warning("WhatsApp queue could not be read", exc_info=True)
            return 0
        for message in claimed:
            self._send_one(message)
        return len(claimed)

    def _send_one(self, message: Claimed) -> None:
        try:
            reason = None
            if not self._allowed(message.to_phone):
                reason = "Delivery is off here (WHATSAPP_DELIVERY_ENABLED=false)"
            elif message.user_id is not None:
                recipient = self._recipient(message.user_id)
                if not recipient.enabled:
                    reason = "WhatsApp is turned off for this person"
                elif recipient.phone != message.to_phone:
                    reason = "The recipient's phone number changed"
            if reason:
                self._finish(message.id, "SKIPPED", reason, None)
                self._delete_document(message)
                return
            body = self._body(message)
            wa_id = self.client.send(body)
            self._finish(message.id, "SENT", None, wa_id)
            self._delete_document(message)
        except WhatsAppApiError as error:
            again = error.retry and message.attempts < MAX_ATTEMPTS
            self._finish(message.id, "QUEUED" if again else "FAILED", str(error), None, again)
            logger.warning("WhatsApp %s to %s failed: %s", message.template, message.id, error)
        except Exception as error:  # noqa: BLE001 - a bad payload must not stop the loop
            self._finish(message.id, "FAILED", str(error)[:500], None)
            logger.warning("WhatsApp %s could not be built", message.template, exc_info=True)

    @staticmethod
    def _delete_document(message: Claimed) -> None:
        document = message.payload.get("document") or {}
        if document.get("path"):
            try:
                Path(document["path"]).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove a queued WhatsApp document", exc_info=True)

    @staticmethod
    def _finish(
        message_id: UUID, status: str, error: str | None, wa_id: str | None, retry: bool = False
    ) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE whatsapp_messages SET status=%s, error=%s, wa_message_id=COALESCE(%s,
                  wa_message_id), sent_at=CASE WHEN %s='SENT' THEN NOW() ELSE sent_at END,
                  send_after=CASE WHEN %s THEN NOW() + make_interval(secs => %s) ELSE send_after END,
                  updated_at=NOW()
                WHERE id=%s
                """,
                (status, error, wa_id or None, status, retry, RETRY_DELAY_SECONDS, message_id),
            )

    def _body(self, message: Claimed) -> dict[str, Any]:
        base: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": message.to_phone,
        }
        payload = message.payload
        if message.template == "TEXT":
            return {**base, "type": "text", "text": {"body": payload["text"]}}
        if message.template == "AUDIO":
            media_id = self.client.upload_media(*self._voice_as_ogg(payload["audio"]))
            return {**base, "type": "audio", "audio": {"id": media_id}}
        spec = TEMPLATES[message.template]
        components: list[dict[str, Any]] = []
        document = payload.get("document")
        if spec.header == "DOCUMENT" and document:
            content = Path(document["path"]).read_bytes()
            media_id = self.client.upload_media(content, "application/pdf", document["filename"])
            components.append(
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "document",
                            "document": {"id": media_id, "filename": document["filename"]},
                        }
                    ],
                }
            )
        components.append(
            {
                "type": "body",
                "parameters": [{"type": "text", "text": text} for text in payload["params"]],
            }
        )
        for index, button in enumerate(payload.get("buttons") or []):
            components.append(
                {
                    "type": "button",
                    "sub_type": "quick_reply",
                    "index": str(index),
                    "parameters": [{"type": "payload", "payload": button}],
                }
            )
        return {
            **base,
            "type": "template",
            "template": {
                "name": spec.name,
                "language": {"code": settings.whatsapp_template_language},
                "components": components,
            },
        }

    @staticmethod
    def _voice_as_ogg(storage_path: str) -> tuple[bytes, str, str]:
        """Browsers record WebM; WhatsApp plays OGG/Opus. Converted with ffmpeg."""
        from app.services.task_file_storage import TaskFileStorage

        source = TaskFileStorage().path_for(storage_path)
        result = subprocess.run(  # noqa: S603 - fixed program, path from our own storage
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(source),
                "-vn",
                "-c:a",
                "libopus",
                "-f",
                "ogg",
                "-",
            ],
            capture_output=True,
            timeout=60,
            check=True,
        )
        return result.stdout, "audio/ogg", "voice-note.ogg"

    # -- Meta's webhook --------------------------------------------------------------------

    def handle_webhook(self, payload: dict[str, Any]) -> None:
        """Delivery statuses, and messages people send us (they open the 24-hour window; the
        client's button presses approve or ask for changes). Never raises."""
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for status in value.get("statuses") or []:
                    try:
                        self._status(status)
                    except Exception:  # noqa: BLE001
                        logger.warning("WhatsApp status update failed", exc_info=True)
                for message in value.get("messages") or []:
                    try:
                        self._inbound(message)
                    except Exception:  # noqa: BLE001
                        logger.warning("WhatsApp inbound message failed", exc_info=True)

    @staticmethod
    def _status(status: dict[str, Any]) -> None:
        state = str(status.get("status") or "").upper()
        column = {"DELIVERED": "delivered_at", "READ": "read_at"}.get(state)
        errors = status.get("errors") or []
        error = (
            "; ".join(
                f"{item.get('code')}: {item.get('title') or item.get('message')}" for item in errors
            )
            or None
        )
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            if state == "FAILED":
                cursor.execute(
                    "UPDATE whatsapp_messages SET status='FAILED', error=%s, updated_at=NOW() "
                    "WHERE wa_message_id=%s",
                    (error, status.get("id")),
                )
            elif column:
                # Statuses can arrive out of order: never move READ back to DELIVERED.
                cursor.execute(
                    f"UPDATE whatsapp_messages SET {column}=COALESCE({column}, NOW()), "
                    "status=CASE WHEN status='READ' THEN status ELSE %s END, updated_at=NOW() "
                    "WHERE wa_message_id=%s",
                    (state, status.get("id")),
                )

    def _inbound(self, message: dict[str, Any]) -> None:
        phone = normalize_phone(f"+{message.get('from', '')}")
        if phone is None:
            return
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO whatsapp_contacts (phone, last_inbound_at) VALUES (%s, NOW()) "
                "ON CONFLICT (phone) DO UPDATE SET last_inbound_at = NOW()",
                (phone,),
            )
        payload = ""
        if message.get("type") == "button":
            payload = str((message.get("button") or {}).get("payload") or "")
        elif message.get("type") == "interactive":
            reply = (message.get("interactive") or {}).get("button_reply") or {}
            payload = str(reply.get("id") or "")
        action, _, task_and_version = payload.partition(":")
        if action not in ("APPROVE", "CHANGES") or self.button_handler is None:
            return
        task, separator, version = task_and_version.partition(":")
        try:
            task_id = UUID(task)
            submission_version = int(version) if separator else None
        except ValueError:
            return
        reply_text = self.button_handler(phone, action, task_id, submission_version)
        if reply_text:
            self.send_text(phone, reply_text)


whatsapp_service = WhatsAppService()
