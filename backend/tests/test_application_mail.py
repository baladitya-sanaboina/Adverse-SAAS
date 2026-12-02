import unittest
from unittest.mock import patch
from uuid import UUID

from app.core.settings import settings
from app.repositories.application_repository import ApplicationNotice
from app.services.application_mail_service import send_notice


class ApplicationNoticeTests(unittest.TestCase):
    notice = ApplicationNotice(
        UUID("2ffcc764-9822-439d-8077-a75448389092"),
        "ADV-2FFCC7649822439D",
        "Asha Rao",
    )

    @patch.object(settings, "mail_delivery_enabled", False)
    @patch.object(settings, "mail_allowed_recipients", "")
    def test_delivery_off_skips_the_careers_email(self):
        with patch("app.services.email_service.smtplib.SMTP") as smtp:
            self.assertFalse(send_notice(self.notice))
        smtp.assert_not_called()

    @patch.object(settings, "mail_delivery_enabled", False)
    @patch.object(settings, "mail_allowed_recipients", "AdverseCareers@gmail.com")
    @patch.object(settings, "smtp_username", "sender@localhost")
    @patch.object(settings, "smtp_use_tls", False)
    @patch.object(settings, "cors_origins", "https://admin.adverseindia.com")
    def test_the_notice_uses_the_existing_smtp_allowlist(self):
        with patch("app.services.email_service.smtplib.SMTP") as smtp:
            self.assertTrue(send_notice(self.notice))
            client = smtp.return_value.__enter__.return_value
            message = client.send_message.call_args.args[0]
            self.assertEqual(
                client.send_message.call_args.kwargs["to_addrs"], ["adversecareers@gmail.com"]
            )

        self.assertEqual(message["To"], "adversecareers@gmail.com")
        self.assertEqual(
            message["Message-ID"],
            "<video-editor-application-2ffcc764-9822-439d-8077-a75448389092@adverseindia.com>",
        )
        link = "https://admin.adverseindia.com/applications?search=ADV-2FFCC7649822439D"
        for content_type in ("plain", "html"):
            content = message.get_body(preferencelist=(content_type,)).get_content()
            self.assertIn(link, content)
            self.assertIn("Asha Rao submitted a Video Editor application.", content)
