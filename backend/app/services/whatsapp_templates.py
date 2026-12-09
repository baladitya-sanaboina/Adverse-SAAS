"""The WhatsApp message templates the app sends (owner request 2026-12-08).

WhatsApp lets a business start a conversation only with a template that Meta approved first.
Each entry below must be created once in WhatsApp Manager (Message templates) with the same
name, category Utility, language English, and exactly this body text; docs/WhatsApp.md lists
them ready to copy. Meta refuses a body that starts or ends with a {{n}} (a full stop after it still counts),
or that has too many {{n}} for its length, hence the sign-off and the fuller wording. {{1}}, {{2}}... are filled in by the app, in order.

Buttons: QUICK_REPLY buttons come back to our webhook with the payload we set when sending
("APPROVE:<task id>"), so the client can approve from WhatsApp.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Header = Literal["NONE", "DOCUMENT"]


@dataclass(frozen=True)
class Template:
    name: str  # the template name in WhatsApp Manager
    body: str  # the approved body text, for docs and tests
    params: int  # how many {{n}} the body has
    header: Header = "NONE"
    quick_replies: tuple[str, ...] = field(default_factory=tuple)  # button labels, in order


TEMPLATES: dict[str, Template] = {
    template.name: template
    for template in (
        Template(
            "chat_mention",
            "You were mentioned by {{1}} in an Adverse chat.\n\n"
            "Open the conversation to read the message: {{2}}\n\n– Adverse India",
            2,
        ),
        Template(
            "task_assigned",
            "New task for you: {{1}}\nClient: {{2}}\nDue: {{3}}\n\nOpen the task: {{4}}\n\n– Adverse India",
            4,
        ),
        Template(
            "task_manager_assigned",
            "You are the manager on {{1}} for {{2}}.\nAssigned to: {{3}}\nDue: {{4}}\n\n"
            "Open the task: {{5}}\n\n– Adverse India",
            5,
        ),
        Template(
            "task_due_reminder",
            "Reminder ({{1}}): {{2}} for {{3}} is due on {{4}}.\n\nOpen the task: {{5}}\n\n– Adverse India",
            5,
        ),
        Template(
            "video_ready_review",
            "Hello {{1}}, your video “{{2}}” is ready for your review.\n\n"
            "Watch it: {{3}}\n\nApprove it, or tell us what to change: {{4}}\n\n– Adverse India",
            4,
            quick_replies=("Approve", "Request changes"),
        ),
        Template(
            "video_review_reminder",
            "Hello {{1}}, a reminder that your video “{{2}}” is waiting for your "
            "review.\n\nWatch it: {{3}}\n\nApprove it, or tell us what to change: {{4}}\n\n– Adverse India",
            4,
            quick_replies=("Approve", "Request changes"),
        ),
        Template(
            "changes_requested",
            "Changes have been requested on the task {{1}} for {{2}}. This is change round "
            "{{3}}, asked by {{4}}.\n\nWhat to change: {{5}}\n\nPlease make these changes "
            "and submit the work again. Open the task here: {{6}}\n\n– Adverse India",
            6,
        ),
        Template(
            "invoice_sent",
            "Hello {{1}}, your invoice {{2}} for {{3}} is attached.\nDue by: {{4}}\n\n"
            "View it in your portal: {{5}}\n\n– Adverse India",
            5,
            header="DOCUMENT",
        ),
        Template(
            "invoice_overdue",
            "Hello {{1}}, invoice {{2}} was due on {{3}} and {{4}} is still to be paid. If you "
            "have already paid, thank you, and please ignore this message.\n\nView it: {{5}}\n\n– Adverse India",
            5,
        ),
        Template(
            "payment_received",
            "Hello {{1}}, we have received your payment of {{2}} on {{3}}. Thank you!",
            3,
        ),
        Template(
            "salary_paid",
            "Hello {{1}}, your salary of {{2}} for {{3}} has been paid.",
            3,
        ),
        Template(
            "topup_received",
            "Hello {{1}}, a top-up of {{2}} has been added to your account on {{3}}. "
            "Thank you!\n\n– Adverse India",
            3,
        ),
        Template(
            "commission_summary",
            "Hello {{1}}, your commission today is {{2}} on {{3}} approved videos.\n"
            "Your commission this month so far is {{4}}.\n\n– Adverse India",
            4,
        ),
        Template(
            "budget_alert",
            "Budget update for {{1}}: {{2}} of the budget is used. {{3}} left.",
            3,
        ),
    )
}
