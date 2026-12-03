"""Access Control (owner request 2026-12-03): the Admin sets which pages and features managers,
employees and clients get, for the whole role and, when needed, for one person.

A person's value for a switch = their own setting, else the role's default set by the Admin, else
the catalog default (what everyone had before). Values are checked on every request by
`require_authenticated_user` (hidden pages and blocked writes answer 403) and sent to the apps in
`/auth/me` so the sidebar and buttons follow them.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.database.connectivity import database_pool
from app.schemas.authentication import AuthContext
from app.services import access_catalog
from app.services.access_catalog import AccessRole
from app.services.authentication_service import AuthenticationError

logger = logging.getLogger(__name__)
ROLES: tuple[AccessRole, ...] = ("MANAGER", "EMPLOYEE", "CLIENT")
ROLE_LABELS = {"MANAGER": "Managers", "EMPLOYEE": "Employees", "CLIENT": "Clients"}
CACHE_SECONDS = 15.0


# -- API shapes ------------------------------------------------------------------------------


class AccessChoiceOut(BaseModel):
    value: str
    label: str
    detail: str


class AccessItemOut(BaseModel):
    key: str
    label: str
    detail: str
    kind: Literal["PAGE", "FEATURE"]
    group: str
    default: str
    choices: list[AccessChoiceOut]


class AccessPersonOut(BaseModel):
    id: UUID
    name: str
    code: str = ""
    email: str = ""
    overrides: dict[str, str]


class AccessRoleOut(BaseModel):
    role: AccessRole
    label: str
    items: list[AccessItemOut]
    defaults: dict[str, str]
    people: list[AccessPersonOut]


class AccessOverview(BaseModel):
    roles: list[AccessRoleOut]


class AccessChange(BaseModel):
    role: AccessRole
    user_id: UUID | None = None
    key: str = Field(min_length=1, max_length=80)
    # None removes the setting (a person goes back to the role default; a role default goes back
    # to the built-in default).
    value: str | None = Field(default=None, max_length=20)


class AccessReset(BaseModel):
    role: AccessRole
    user_id: UUID


# -- storage ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class SettingRow:
    role: str
    user_id: UUID | None
    key: str
    value: str


@dataclass(frozen=True)
class PersonRow:
    id: UUID
    name: str
    code: str
    email: str


class AccessRepository:
    def settings(self, company_id: UUID) -> list[SettingRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT role, user_id, key, value FROM access_settings WHERE company_id=%s",
                (company_id,),
            )
            return [SettingRow(*row) for row in cursor.fetchall()]

    def values_for(self, company_id: UUID, role: str, user_id: UUID) -> list[SettingRow]:
        with database_pool.connection(timeout=2) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT role, user_id, key, value FROM access_settings "
                "WHERE company_id=%s AND role=%s AND (user_id IS NULL OR user_id=%s)",
                (company_id, role, user_id),
            )
            return [SettingRow(*row) for row in cursor.fetchall()]

    def put(
        self,
        company_id: UUID,
        role: str,
        user_id: UUID | None,
        key: str,
        value: str | None,
        by: UUID,
    ) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM access_settings WHERE company_id=%s AND role=%s AND key=%s "
                "AND user_id IS NOT DISTINCT FROM %s",
                (company_id, role, key, user_id),
            )
            if value is not None:
                cursor.execute(
                    "INSERT INTO access_settings (company_id, role, user_id, key, value, "
                    "updated_by_id) VALUES (%s, %s, %s, %s, %s, %s)",
                    (company_id, role, user_id, key, value, by),
                )

    def reset(self, company_id: UUID, role: str, user_id: UUID) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM access_settings WHERE company_id=%s AND role=%s AND user_id=%s",
                (company_id, role, user_id),
            )

    def people(self, company_id: UUID, role: AccessRole) -> list[PersonRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            if role == "CLIENT":
                cursor.execute(
                    """
                    SELECT u.id, c.name, COALESCE(c.code, ''), u.email
                    FROM clients c JOIN users u ON u.id = c.user_id
                    WHERE c.company_id = %s AND c.status = 'ACTIVE'
                      AND u.status IN ('ACTIVE', 'PENDING_VERIFICATION')
                    ORDER BY c.name
                    """,
                    (company_id,),
                )
            else:
                cursor.execute(
                    """
                    SELECT u.id, u.name, COALESCE(e.employee_code, ''), u.email
                    FROM users u
                    JOIN roles r ON r.id = u.role_id
                    LEFT JOIN employees e ON e.user_id = u.id AND e.company_id = u.company_id
                    WHERE u.company_id = %s AND r.code = %s
                      AND u.status IN ('ACTIVE', 'PENDING_VERIFICATION')
                    ORDER BY u.name
                    """,
                    (company_id, f"COMPANY_{role}"),
                )
            return [PersonRow(*row) for row in cursor.fetchall()]


# -- telling people --------------------------------------------------------------------------


def tell_people(
    company_id: UUID, role: AccessRole, user_ids: list[UUID], lines: list[str], by: UUID
) -> None:
    """Clients get the mail at their own Gmail; managers and employees in their Adverse
    mailbox (owner request 2026-12-03)."""
    subject = "Your access in Adverse changed"
    intro = "Your admin changed what you can use in Adverse:"
    if role == "CLIENT":
        from app.services.outbound_mail import app_url, deliver

        for user_id in user_ids:
            deliver(
                company_id,
                to_email=None,
                user_id=user_id,
                subject=subject,
                title="Your access changed",
                lines=[intro, *lines, "Ask your admin if you need something else."],
                action_label="Open Adverse",
                action_url=app_url("client", "/dashboard"),
                eyebrow="Access",
            )
        return
    from app.services.mail_service import mail_card, mail_service

    mail_service.system(
        company_id,
        list(user_ids),
        subject,
        "\n".join([intro, *lines, "", "Ask your admin if you need something else."]),
        link="/dashboard",
        notify=True,
        sender_id=by,
        category="PRIMARY",
        card=mail_card(
            "Your access changed",
            lines=[intro, *lines, "Ask your admin if you need something else."],
        ),
    )


# -- service ---------------------------------------------------------------------------------


class AccessControlService:
    def __init__(
        self,
        repository: AccessRepository | None = None,
        mailer: Callable[[UUID, AccessRole, list[UUID], list[str], UUID], None] | None = None,
    ) -> None:
        self.repository = repository or AccessRepository()
        # Tell people when their access changes (owner request 2026-12-03). Off when a test
        # passes its own repository and no mailer.
        self.mailer = mailer if mailer is not None else (None if repository else tell_people)
        self._cache: dict[UUID, tuple[float, dict[str, str]]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _admin(context: AuthContext) -> UUID:
        if context.role != "COMPANY_ADMIN" or context.company_id is None:
            raise AuthenticationError(
                403, "COMPANY_ADMIN_REQUIRED", "Only the Company Admin manages access."
            )
        return context.company_id

    # What one person gets ----------------------------------------------------------------

    def values(self, context: AuthContext) -> dict[str, str]:
        """Every switch for this person; {} for roles Access Control does not cover."""
        role = access_catalog.ROLE_CODES.get(context.role)
        if role is None or context.company_id is None:
            return {}
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(context.user_id)
            if cached and now - cached[0] < CACHE_SECONDS:
                return cached[1]
        values = access_catalog.defaults(role)
        rows = self.repository.values_for(context.company_id, role, context.user_id)
        for row in sorted(rows, key=lambda item: item.user_id is not None):
            if access_catalog.find(role, row.key) is not None:
                values[row.key] = row.value
        with self._lock:
            self._cache[context.user_id] = (now, values)
        return values

    def check(self, context: AuthContext, method: str, path: str) -> None:
        """Refuse a request behind a hidden page or a blocked level (called for every request)."""
        role = access_catalog.ROLE_CODES.get(context.role)
        if role is None:
            return
        reason = access_catalog.refusal(role, self.values(context), method, path)
        if reason is not None:
            raise AuthenticationError(403, "ACCESS_TURNED_OFF", reason)

    def forget(self) -> None:
        with self._lock:
            self._cache.clear()

    # The Admin's page ------------------------------------------------------------------------

    def overview(self, context: AuthContext) -> AccessOverview:
        company_id = self._admin(context)
        rows = self.repository.settings(company_id)
        roles: list[AccessRoleOut] = []
        for role in ROLES:
            items = access_catalog.items_for(role)
            known = {entry.key for entry in items}
            defaults = access_catalog.defaults(role)
            defaults.update(
                {
                    row.key: row.value
                    for row in rows
                    if row.role == role and row.user_id is None and row.key in known
                }
            )
            people = [
                AccessPersonOut(
                    id=person.id,
                    name=person.name,
                    code=person.code,
                    email=person.email,
                    overrides={
                        row.key: row.value
                        for row in rows
                        if row.role == role and row.user_id == person.id and row.key in known
                    },
                )
                for person in self.repository.people(company_id, role)
            ]
            roles.append(
                AccessRoleOut(
                    role=role,
                    label=ROLE_LABELS[role],
                    items=[
                        AccessItemOut(
                            key=entry.key,
                            label=entry.label,
                            detail=entry.detail,
                            kind=entry.kind,
                            group=entry.group,
                            default=entry.default,
                            choices=[
                                AccessChoiceOut(
                                    value=choice.value, label=choice.label, detail=choice.detail
                                )
                                for choice in entry.choices
                            ],
                        )
                        for entry in items
                    ],
                    defaults=defaults,
                    people=people,
                )
            )
        return AccessOverview(roles=roles)

    def change(self, context: AuthContext, request: AccessChange) -> AccessOverview:
        company_id = self._admin(context)
        entry = access_catalog.find(request.role, request.key)
        if entry is None:
            raise AuthenticationError(404, "ACCESS_ITEM_NOT_FOUND", "That switch does not exist.")
        if request.value is not None and request.value not in {c.value for c in entry.choices}:
            raise AuthenticationError(422, "ACCESS_VALUE_INVALID", "Choose one of the options.")
        if request.user_id is not None and request.user_id not in {
            person.id for person in self.repository.people(company_id, request.role)
        }:
            raise AuthenticationError(
                404, "PERSON_NOT_FOUND", f"That person is not one of your {request.role.lower()}s."
            )
        people = self.repository.people(company_id, request.role)
        before = self._effective(company_id, request.role, people)
        self.repository.put(
            company_id, request.role, request.user_id, request.key, request.value, context.user_id
        )
        self.forget()
        self._tell(company_id, request.role, people, before, context.user_id)
        return self.overview(context)

    def reset(self, context: AuthContext, request: AccessReset) -> AccessOverview:
        company_id = self._admin(context)
        people = [
            person
            for person in self.repository.people(company_id, request.role)
            if person.id == request.user_id
        ]
        before = self._effective(company_id, request.role, people)
        self.repository.reset(company_id, request.role, request.user_id)
        self.forget()
        self._tell(company_id, request.role, people, before, context.user_id)
        return self.overview(context)

    def _effective(
        self, company_id: UUID, role: AccessRole, people: list[PersonRow]
    ) -> dict[UUID, dict[str, str]]:
        """Every person's value for every switch, from the stored settings."""
        rows = self.repository.settings(company_id)
        base = access_catalog.defaults(role)
        base.update({r.key: r.value for r in rows if r.role == role and r.user_id is None})
        result: dict[UUID, dict[str, str]] = {}
        for person in people:
            values = dict(base)
            values.update(
                {r.key: r.value for r in rows if r.role == role and r.user_id == person.id}
            )
            result[person.id] = values
        return result

    def _tell(
        self,
        company_id: UUID,
        role: AccessRole,
        people: list[PersonRow],
        before: dict[UUID, dict[str, str]],
        by: UUID,
    ) -> None:
        """Mail everyone whose access really changed: clients at their Gmail, managers and
        employees in their Adverse mailbox (owner request 2026-12-03)."""
        if self.mailer is None or not people:
            return
        after = self._effective(company_id, role, people)
        for person in people:
            lines: list[str] = []
            for entry in access_catalog.items_for(role):
                old = before.get(person.id, {}).get(entry.key)
                new = after.get(person.id, {}).get(entry.key)
                if old == new or new is None:
                    continue
                choice = next((c for c in entry.choices if c.value == new), None)
                if choice is not None:
                    lines.append(f"{entry.label}: {choice.label}. {choice.detail}")
            if lines:
                try:
                    self.mailer(company_id, role, [person.id], lines, by)
                except Exception:  # noqa: BLE001 - the change is saved even if a mail fails
                    logger.warning("Access change mail failed", exc_info=True)


access_control_service = AccessControlService()
