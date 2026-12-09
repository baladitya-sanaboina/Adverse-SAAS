"""WhatsApp Cloud API helpers (owner request 2026-12-08): no network, no database."""

import hashlib
import hmac
import re
import unittest
from datetime import datetime
from typing import Any
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import SecretStr

from app.core.settings import settings
from app.services.whatsapp_service import (
    Claimed,
    Recipient,
    WhatsAppService,
    clean_param,
    normalize_phone,
    quiet_delay,
    verify_signature,
)
from app.services.whatsapp_templates import TEMPLATES

IST = ZoneInfo("Asia/Kolkata")


class FakeGraph:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.uploads: list[tuple[str, str]] = []

    def send(self, body: dict[str, Any]) -> str:
        self.sent.append(body)
        return "wamid.1"

    def upload_media(self, content: bytes, mime: str, filename: str) -> str:
        self.uploads.append((mime, filename))
        return "media-1"


class PhoneTest(unittest.TestCase):
    def test_stored_formats_become_country_code_and_number(self) -> None:
        for raw in ("+91 93925 13422", "9392513422", "09392513422", "+91-93925-13422"):
            self.assertEqual(normalize_phone(raw), "919392513422", raw)
        self.assertEqual(normalize_phone("+1 415 555 0100"), "14155550100")
        self.assertEqual(normalize_phone("0044 20 7946 0958"), "442079460958")
        for bad in (None, "", "12345", "+0 123 456 7890"):
            self.assertIsNone(normalize_phone(bad), bad)


class ParamTest(unittest.TestCase):
    def test_params_have_no_new_lines_and_are_never_empty(self) -> None:
        self.assertEqual(clean_param("Line one\nLine two\tend"), "Line one · Line two · end")
        self.assertEqual(clean_param("a      b"), "a b")
        self.assertEqual(clean_param(""), "-")
        self.assertEqual(clean_param(None), "-")
        self.assertTrue(clean_param("x" * 2000).endswith("…"))

    def test_every_template_has_as_many_placeholders_as_params(self) -> None:
        for name, template in TEMPLATES.items():
            found = sorted({int(n) for n in re.findall(r"\{\{(\d+)\}\}", template.body)})
            self.assertEqual(found, list(range(1, template.params + 1)), name)
            self.assertRegex(name, r"^[a-z0-9_]+$")

    def test_no_template_starts_or_ends_with_a_variable(self) -> None:
        # Meta refuses such templates when they are submitted for approval.
        for name, template in TEMPLATES.items():
            body = template.body.strip()
            # A full stop after the last {{n}} still counts as ending with it.
            self.assertFalse(body.startswith("{{") or body.rstrip(" .!?,:;").endswith("}}"), name)


class QuietHoursTest(unittest.TestCase):
    def test_messages_wait_until_eight_in_the_morning(self) -> None:
        self.assertEqual(quiet_delay(datetime(2026, 12, 8, 21, 59, tzinfo=IST), 22, 8), 0)
        self.assertEqual(quiet_delay(datetime(2026, 12, 8, 22, 0, tzinfo=IST), 22, 8), 10 * 3600)
        self.assertEqual(quiet_delay(datetime(2026, 12, 9, 7, 30, tzinfo=IST), 22, 8), 1800)
        self.assertEqual(quiet_delay(datetime(2026, 12, 9, 8, 0, tzinfo=IST), 22, 8), 0)
        self.assertEqual(quiet_delay(datetime(2026, 12, 9, 3, 0, tzinfo=IST), 8, 8), 0)


class SignatureTest(unittest.TestCase):
    def test_only_metas_signature_is_accepted(self) -> None:
        body = b'{"entry":[]}'
        good = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
        with patch.object(settings, "whatsapp_app_secret", SecretStr("app-secret")):
            self.assertTrue(verify_signature(body, good))
            self.assertFalse(verify_signature(body + b" ", good))
            self.assertFalse(verify_signature(body, None))
        with patch.object(settings, "whatsapp_app_secret", SecretStr("")):
            self.assertFalse(verify_signature(body, good))


class MessageBodyTest(unittest.TestCase):
    def test_user_can_turn_off_a_message_while_queued(self) -> None:
        graph = FakeGraph()
        service = WhatsAppService(graph)  # type: ignore[arg-type]
        message = Claimed(uuid4(), "919876543210", "chat_mention", {}, 1, uuid4())
        with (
            patch.object(service, "_allowed", return_value=True),
            patch.object(service, "_recipient", return_value=Recipient(message.to_phone, False)),
            patch.object(service, "_finish") as finish,
        ):
            service._send_one(message)
        self.assertEqual(graph.sent, [])
        finish.assert_called_once_with(
            message.id, "SKIPPED", "WhatsApp is turned off for this person", None
        )

    def test_template_with_quick_reply_buttons(self) -> None:
        graph = FakeGraph()
        service = WhatsAppService(graph)  # type: ignore[arg-type]
        task = uuid4()
        body = service._body(
            Claimed(
                uuid4(),
                "919392513422",
                "video_ready_review",
                {
                    "params": ["Client B", "Launch reel", "https://drive/x", "https://c/reviews"],
                    "buttons": [f"APPROVE:{task}", f"CHANGES:{task}"],
                },
                1,
            )
        )
        self.assertEqual(body["to"], "919392513422")
        self.assertEqual(body["template"]["name"], "video_ready_review")
        components = body["template"]["components"]
        self.assertEqual(components[0]["type"], "body")
        self.assertEqual(len(components[0]["parameters"]), 4)
        self.assertEqual(
            [c["parameters"][0]["payload"] for c in components[1:]],
            [f"APPROVE:{task}", f"CHANGES:{task}"],
        )
        self.assertEqual([c["index"] for c in components[1:]], ["0", "1"])

    def test_invoice_template_uploads_the_pdf_as_its_header(self) -> None:
        import tempfile
        from pathlib import Path

        graph = FakeGraph()
        service = WhatsAppService(graph)  # type: ignore[arg-type]
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "invoice.pdf"
            pdf.write_bytes(b"%PDF-1.4")
            body = service._body(
                Claimed(
                    uuid4(),
                    "919392513422",
                    "invoice_sent",
                    {
                        "params": ["Client B", "INV-0001", "₹4,000.00", "20 Dec 2026", "https://c"],
                        "document": {"path": str(pdf), "filename": "INV-0001.pdf"},
                    },
                    1,
                )
            )
        header = body["template"]["components"][0]
        self.assertEqual(header["type"], "header")
        self.assertEqual(header["parameters"][0]["document"]["id"], "media-1")
        self.assertEqual(graph.uploads, [("application/pdf", "INV-0001.pdf")])

    def test_wrong_number_of_params_is_never_queued(self) -> None:
        service = WhatsAppService(FakeGraph())  # type: ignore[arg-type]
        with patch.object(service, "_queue") as queue:
            service.send_template(None, "salary_paid", ["only one"], phone="+919392513422")
            queue.assert_not_called()


class WebhookTest(unittest.TestCase):
    def test_statuses_and_button_presses_are_handled(self) -> None:
        service = WhatsAppService(FakeGraph())  # type: ignore[arg-type]
        task = uuid4()
        pressed: list[tuple[str, str, Any, int | None]] = []
        service.button_handler = lambda phone, action, task_id, version: (
            pressed.append((phone, action, task_id, version)) or "Thank you!"
        )
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [{"id": "wamid.1", "status": "read"}],
                                "messages": [
                                    {
                                        "from": "919392513422",
                                        "type": "button",
                                        "button": {
                                            "payload": f"APPROVE:{task}:2",
                                            "text": "Approve",
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        with (
            patch.object(WhatsAppService, "_status") as status,
            patch("app.services.whatsapp_service.database_pool"),
            patch.object(service, "send_text") as reply,
        ):
            service.handle_webhook(payload)
        status.assert_called_once()
        self.assertEqual(pressed, [("919392513422", "APPROVE", task, 2)])
        reply.assert_called_once_with("919392513422", "Thank you!")


if __name__ == "__main__":
    unittest.main()
