"""A client whose notification emails the Admin turned off gets no outside email (2026-12-03)."""

from __future__ import annotations

import unittest
from unittest.mock import patch
from uuid import uuid4

from app.services import outbound_mail


class ClientMuteTest(unittest.TestCase):
    def send(self, muted: bool) -> tuple[bool, bool]:
        with (
            patch.object(outbound_mail, "_client_muted", return_value=muted),
            patch.object(outbound_mail, "user_email", return_value="client@gmail.com"),
            patch.object(outbound_mail, "_to_mailbox") as mailbox,
            patch.object(outbound_mail.threading, "Thread") as thread,
        ):
            outbound_mail.deliver(
                uuid4(),
                to_email=None,
                user_id=uuid4(),
                subject="Your video is edited",
                title="Your video is edited",
                lines=["Hello"],
                mailbox_user=uuid4(),
            )
            return mailbox.called, thread.called

    def test_muted_client_keeps_the_mailbox_but_gets_no_email(self) -> None:
        self.assertEqual(self.send(muted=True), (True, False))
        self.assertEqual(self.send(muted=False), (True, True))


if __name__ == "__main__":
    unittest.main()
