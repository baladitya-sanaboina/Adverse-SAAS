"""What the Admin can switch on or off for managers, employees and clients (owner request
2026-12-03, "Access Control").

Every switch lives in this one list. Each item says which role it is for, the choices in its
dropdown, the default (what everyone had before Access Control existed, so nothing changes until
the Admin changes it) and which API paths it guards. A new client feature is added here and then
shows up on the Access Control page, in the sidebar filter and in the server check by itself.

Kinds:
- PAGE: Show / Hide. Hidden pages leave the sidebar and their API paths answer 403.
- FEATURE: a level such as No access / View / Edit / Create. "NONE" hides the page like a PAGE,
  the other levels block only the writes listed for them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

AccessRole = Literal["MANAGER", "EMPLOYEE", "CLIENT"]
ROLE_CODES: dict[str, AccessRole] = {
    "COMPANY_MANAGER": "MANAGER",
    "COMPANY_EMPLOYEE": "EMPLOYEE",
    "COMPANY_CLIENT": "CLIENT",
}
HIDDEN = ("OFF", "NONE")
WRITES = ("POST", "PUT", "PATCH", "DELETE")


@dataclass(frozen=True)
class Choice:
    value: str
    label: str
    detail: str


@dataclass(frozen=True)
class Block:
    """Requests refused at a level: methods on a path pattern (regex on the path after the API
    prefix)."""

    methods: tuple[str, ...]
    pattern: str


@dataclass(frozen=True)
class AccessItem:
    key: str
    label: str
    detail: str
    kind: Literal["PAGE", "FEATURE"]
    group: str
    choices: tuple[Choice, ...]
    default: str
    # API path prefixes behind the page; refused when the item is hidden.
    paths: tuple[str, ...] = ()
    # Extra refusals per level (FEATURE only).
    blocks: dict[str, tuple[Block, ...]] = field(default_factory=dict)
    # Sidebar link this item controls in that role's app.
    href: str | None = None


SHOW = (
    Choice("ON", "Show", "The page is in their sidebar and works."),
    Choice("OFF", "Hide", "The page leaves their sidebar and its data is refused."),
)


def page(
    key: str,
    label: str,
    detail: str,
    group: str,
    href: str,
    paths: tuple[str, ...] = (),
    default: str = "ON",
) -> AccessItem:
    return AccessItem(
        key=key,
        label=label,
        detail=detail,
        kind="PAGE",
        group=group,
        choices=SHOW,
        default=default,
        paths=paths,
        href=href,
    )


STAFF_TASKS = AccessItem(
    key="feature.tasks",
    label="Tasks",
    detail="Their tasks board and the work on each task.",
    kind="FEATURE",
    group="Work",
    choices=(
        Choice("NONE", "No access", "No My Tasks page."),
        Choice("VIEW", "View", "Sees their tasks but cannot move, comment on or upload to them."),
        Choice("EDIT", "Edit", "Works on their tasks: status, comments and files."),
    ),
    default="EDIT",
    paths=("/workspace/tasks",),
    blocks={
        "VIEW": (
            Block(
                WRITES,
                r"^/workspace/tasks/[^/]+/(status|comments|files|blocker|video-link|changes)",
            ),
        )
    },
    href="/tasks",
)

STAFF_CALENDAR = AccessItem(
    key="feature.content_calendar",
    label="Content Calendar",
    detail="Content calendars of the clients they have access to.",
    kind="FEATURE",
    group="Work",
    choices=(
        Choice("NONE", "No access", "No Content Calendar page."),
        Choice("VIEW", "View", "Sees the plan but never adds videos."),
        Choice("CREATE", "Create", "Adds videos for clients where they have Create access."),
    ),
    default="CREATE",
    paths=("/workspace/content-calendar",),
    blocks={"VIEW": (Block(WRITES, r"^/workspace/content-calendar"),)},
    href="/content-calendar",
)

CLIENT_CALENDAR = AccessItem(
    key="feature.content_calendar",
    label="Content Calendar",
    detail="Their own content calendar.",
    kind="FEATURE",
    group="Work",
    choices=(
        Choice("NONE", "No access", "No Content Calendar page."),
        Choice("VIEW", "View", "Sees the plan and progress only."),
        Choice("EDIT", "Edit", "Changes their entries and ticks progress, but adds nothing."),
        Choice("CREATE", "Create", "Also adds and deletes entries."),
    ),
    default="CREATE",
    paths=("/client-portal/calendar",),
    blocks={
        "VIEW": (Block(WRITES, r"^/client-portal/calendar"),),
        "EDIT": (
            Block(("POST",), r"^/client-portal/calendar(?:/plan)?/?$"),
            Block(("DELETE",), r"^/client-portal/calendar/[^/]+$"),
        ),
    },
    href="/calendar",
)

# Job applications (owner request 2026-12-08): the Admin's Applications page, for a manager or
# employee only when the Admin gives it to them. Off for everyone until then.
STAFF_APPLICATIONS = AccessItem(
    key="feature.applications",
    label="Careers",
    detail="Job openings and applications submitted through the website.",
    kind="FEATURE",
    group="People",
    choices=(
        Choice("NONE", "No access", "No Careers page."),
        Choice("VIEW", "View", "Views openings and applications."),
        Choice(
            "MANAGE", "Manage", "Views openings, updates hiring stages and can delete applications."
        ),
    ),
    default="NONE",
    paths=("/workspace/applications", "/workspace/careers"),
    blocks={"VIEW": (Block(WRITES, r"^/workspace/applications"),)},
    href="/careers",
)

# Expenses (owner request 2026-12-11): the Admin's own spending notebook, apart from payments.
# Nobody but the Admin until the Admin gives it to someone here.
STAFF_EXPENSES = AccessItem(
    key="feature.expenses",
    label="Expenses",
    detail="The Admin's expense notebook with bill images. Not part of payments or earnings.",
    kind="FEATURE",
    group="Money",
    choices=(
        Choice("NONE", "No access", "No Expenses page."),
        Choice("VIEW", "View", "Sees the expenses, totals and bills."),
        Choice("EDIT", "Add & edit", "Also adds, edits and deletes expenses and bills."),
    ),
    default="NONE",
    paths=("/workspace/expenses",),
    blocks={"VIEW": (Block(WRITES, r"^/workspace/expenses"),)},
    href="/expenses",
)

STAFF_LEAVE = page(
    "page.leave",
    "Leave & Team Availability",
    "Request leave and view their own leave history.",
    "People",
    "/leave",
    ("/company/leave/me",),
    default="OFF",
)

STAFF_BRAND_LIBRARY = page(
    "page.brand_library",
    "Client Brand Library",
    "View brand assets for clients they can access.",
    "Work",
    "/brand-library",
    ("/workspace/brand-library",),
    default="OFF",
)

# Reviews (owner request 2026-12-11): every video in review with its versions and changes.
# On for everyone; the Admin can hide it per role or per person.
STAFF_REVIEWS = page(
    "page.reviews",
    "Reviews",
    "Videos in review on the tasks they are assigned to or monitor.",
    "Work",
    "/reviews",
    ("/workspace/reviews",),
)

CLIENT_REVIEWS = page(
    "page.reviews",
    "Reviews",
    "Watch each video version, approve it or ask for changes.",
    "Work",
    "/reviews",
    ("/client-portal/reviews",),
)

CATALOG: dict[AccessRole, tuple[AccessItem, ...]] = {
    "MANAGER": (
        STAFF_TASKS,
        STAFF_REVIEWS,
        STAFF_CALENDAR,
        STAFF_LEAVE,
        STAFF_BRAND_LIBRARY,
        page(
            "page.work_calendar",
            "Work Calendar",
            "Their tasks by due date and meetings.",
            "Work",
            "/calendar",
            ("/workspace/calendar",),
        ),
        page(
            "page.agenda",
            "Calendar",
            "Events, meetings and todos.",
            "Work",
            "/agenda",
            ("/agenda",),
        ),
        page(
            "page.earnings",
            "My Earnings",
            "Their commission for each video.",
            "Money",
            "/earnings",
            ("/workspace/earnings",),
        ),
        page(
            "page.sheets",
            "Payment Sheets",
            "Their payment sheets and statements.",
            "Money",
            "/sheets",
            ("/workspace/earnings",),
        ),
        page("page.chat", "Chat", "Chats and calls.", "Talk", "/chat", ("/chat",)),
        page("page.mail", "Mail", "The internal mailbox.", "Talk", "/mail", ("/mail",)),
        page(
            "page.team", "Team", "The team list.", "People", "/employees", ("/company/employees",)
        ),
        page("page.clients", "Clients", "The client list.", "People", "/clients", ("/clients",)),
        page("page.crm", "CRM", "Leads and the sales pipeline.", "People", "/crm", ("/crm",)),
        STAFF_APPLICATIONS,
        STAFF_EXPENSES,
    ),
    "EMPLOYEE": (
        STAFF_TASKS,
        STAFF_REVIEWS,
        STAFF_CALENDAR,
        STAFF_LEAVE,
        STAFF_BRAND_LIBRARY,
        page(
            "page.work_calendar",
            "Work Calendar",
            "Their tasks by due date and meetings.",
            "Work",
            "/calendar",
            ("/workspace/calendar",),
        ),
        page(
            "page.agenda",
            "Calendar",
            "Events, meetings and todos.",
            "Work",
            "/agenda",
            ("/agenda",),
        ),
        page(
            "page.salary",
            "My Salary",
            "Their salary and payslips.",
            "Money",
            "/salary",
            ("/workspace/salary", "/workspace/earnings/salary"),
        ),
        page("page.chat", "Chat", "Chats and calls.", "Talk", "/chat", ("/chat",)),
        page("page.mail", "Mail", "The internal mailbox.", "Talk", "/mail", ("/mail",)),
        page("page.clients", "Clients", "The client list.", "People", "/clients", ("/clients",)),
        page("page.crm", "CRM", "Leads and the sales pipeline.", "People", "/crm", ("/crm",)),
        STAFF_APPLICATIONS,
        STAFF_EXPENSES,
    ),
    "CLIENT": (
        CLIENT_CALENDAR,
        CLIENT_REVIEWS,
        # Campaigns (owner request 2026-12-03): a creator's own brand deals. Hidden for every
        # client until the Admin turns it on for them; the Admin never sees the campaigns.
        page(
            "page.campaigns",
            "Campaigns",
            "Their brand campaigns, payments and creator invoices.",
            "Work",
            "/campaigns",
            ("/client-portal/campaigns",),
            default="OFF",
        ),
        page(
            "page.billing",
            "Billing",
            "Their payments, sheets and invoices.",
            "Money",
            "/billing",
            ("/client-portal/billing", "/client-portal/invoices"),
        ),
        page("page.chat", "Chat", "Chats and calls with the team.", "Talk", "/chat", ("/chat",)),
        page("page.mail", "Mail", "The internal mailbox.", "Talk", "/mail", ("/mail",)),
    ),
}

# Paths that stay open even when their page is hidden: the top bar status, the people list on the
# dashboard and the unread badge use them on every page.
ALWAYS_OPEN = (re.compile(r"^/chat/(status|people|unread)"),)


def items_for(role: AccessRole) -> tuple[AccessItem, ...]:
    return CATALOG[role]


def find(role: AccessRole, key: str) -> AccessItem | None:
    return next((entry for entry in CATALOG[role] if entry.key == key), None)


def defaults(role: AccessRole) -> dict[str, str]:
    return {entry.key: entry.default for entry in CATALOG[role]}


def refusal(role: AccessRole, values: dict[str, str], method: str, path: str) -> str | None:
    """Why this request is refused (a sentence for the person), or None when it is allowed."""
    if any(pattern.match(path) for pattern in ALWAYS_OPEN):
        return None
    # A path is closed when every page that uses it is hidden (Earnings and Payment Sheets share
    # the earnings API: hiding one still lets the other work).
    owners: dict[str, list[AccessItem]] = {}
    for entry in CATALOG[role]:
        for prefix in entry.paths:
            if path == prefix or path.startswith(prefix.rstrip("/") + "/"):
                owners.setdefault(prefix, []).append(entry)
    for entries in owners.values():
        if all(values.get(entry.key, entry.default) in HIDDEN for entry in entries):
            return f"{entries[0].label} is turned off for you. Ask your admin if you need it."
    upper = method.upper()
    for entry in CATALOG[role]:
        level = values.get(entry.key, entry.default)
        for block in entry.blocks.get(level, ()):
            if upper in block.methods and re.match(block.pattern, path):
                return (
                    f"Your {entry.label} access is {level.lower()} only. "
                    "Ask your admin if you need more."
                )
    return None
