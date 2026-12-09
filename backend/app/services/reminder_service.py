"""Daily reminders (owner decisions 2026-11-15), checked every 15 minutes in the background.

- Tasks due tomorrow, and overdue tasks: a mail in the assignee's internal mailbox, once a day.
- Sent invoices past their due date by 1, 7 and 14 days: an email to the client (with a bell
  notification) and a copy in the admins' internal mailbox. Stops once the invoice is paid.
Nothing is sent before 9 am in the company's own timezone. A Redis lock makes sure only one
backend process runs the check, and Redis keys make sure each reminder goes out once.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.database.connectivity import database_pool
from app.services import application_mail_service, realtime

logger = logging.getLogger(__name__)

CHECK_SECONDS = 15 * 60
SEND_FROM_HOUR = 9
OVERDUE_DAYS = (1, 7, 14)
DAY = 24 * 60 * 60


def _companies() -> list[tuple[UUID, str]]:
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.id, COALESCE(NULLIF(d.timezone,''), NULLIF(c.timezone,''), 'UTC') "
            "FROM companies c LEFT JOIN company_tenant_defaults d ON d.company_id = c.id "
            "WHERE EXISTS (SELECT 1 FROM tasks t WHERE t.company_id = c.id) "
            "OR EXISTS (SELECT 1 FROM invoices i WHERE i.company_id = c.id)"
        )
        return [(row[0], str(row[1])) for row in cursor.fetchall()]


def _due_tasks(company_id: UUID, today: date) -> list[tuple]:  # type: ignore[type-arg]
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT t.id, t.number, t.title, t.due_date, t.assignee_user_id, c.name, "
            "t.monitor_user_id "
            "FROM tasks t JOIN clients c ON c.id = t.client_id "
            "WHERE t.company_id = %s AND t.assignee_user_id IS NOT NULL AND t.due_date IS NOT NULL "
            "AND t.status IN ('ASSIGNED','IN_PROGRESS') AND t.due_date <= %s",
            (company_id, today + timedelta(days=1)),
        )
        return list(cursor.fetchall())


def _overdue_invoices(company_id: UUID, today: date) -> list[tuple]:  # type: ignore[type-arg]
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT i.id, i.prefix, i.number, i.client_id, i.due_date, i.currency, "
            "i.subtotal + i.tax_amount - i.payments_total, c.name "
            "FROM invoices i JOIN clients c ON c.id = i.client_id "
            "WHERE i.company_id = %s AND i.status = 'SENT' AND i.due_date IS NOT NULL "
            "AND i.due_date < %s",
            (company_id, today),
        )
        return list(cursor.fetchall())


COMMISSION_SUMMARY_HOUR = 21  # before WhatsApp quiet hours start at 22:00


def _commission_today(company_id: UUID, tz: str, today: date) -> list[tuple]:  # type: ignore[type-arg]
    """Managers with commission approved today: (user, name, currency, videos today, amount
    today, amount this month)."""
    local = "((t.approved_at) AT TIME ZONE 'UTC' AT TIME ZONE %(tz)s)::date"
    with database_pool.connection(timeout=5) as connection, connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT t.assignee_user_id, u.name, t.currency,
              COUNT(*) FILTER (WHERE {local} = %(today)s),
              COALESCE(SUM(t.commission_final) FILTER (WHERE {local} = %(today)s), 0),
              COALESCE(SUM(t.commission_final), 0)
            FROM tasks t JOIN users u ON u.id = t.assignee_user_id
            WHERE t.company_id = %(company)s AND t.assignee_type = 'MANAGER'
              AND t.status IN ('APPROVED','COMPLETED') AND t.approved_at IS NOT NULL
              AND {local} BETWEEN %(month)s AND %(today)s
            GROUP BY t.assignee_user_id, u.name, t.currency
            HAVING COUNT(*) FILTER (WHERE {local} = %(today)s) > 0
            """,
            {"company": company_id, "tz": tz, "today": today, "month": today.replace(day=1)},
        )
        return list(cursor.fetchall())


def _first(key: str, seconds: int) -> bool:
    return bool(realtime._redis().set(f"reminders:{key}", "1", nx=True, ex=seconds))


def run_once(now: datetime | None = None) -> None:
    from app.services.mail_service import mail_service
    from app.services.notification_service import notification_service
    from app.services.outbound_mail import app_url, deliver
    from app.services.task_events import money_text
    from app.services.whatsapp_service import whatsapp_service

    def _app_of(user_id: UUID) -> str:
        from app.repositories.task_repository import TaskRepository

        try:
            return TaskRepository().user_app_role(user_id)
        except Exception:  # noqa: BLE001
            return "EMPLOYEE"

    for company_id, tz in _companies():
        try:
            zone = ZoneInfo(tz)
        except Exception:  # noqa: BLE001
            zone = ZoneInfo("UTC")
        local = (now or datetime.now(zone)).astimezone(zone)
        if local.hour < SEND_FROM_HOUR:
            continue
        today = local.date()
        for task_id, number, title, due, assignee, client, manager in _due_tasks(company_id, today):
            late = due < today
            label = "Overdue" if late else "Due tomorrow" if due > today else "Due today"
            if not _first(f"task:{task_id}:{today}", 2 * DAY):
                continue
            # WhatsApp to the person doing it and the task's manager (owner request 2026-12-08).
            for person, app in ((assignee, None), (manager, "MANAGER")):
                if person is None or (app and person == assignee):
                    continue
                link_app = app or _app_of(person)
                whatsapp_service.send_template(
                    company_id,
                    "task_due_reminder",
                    [
                        label,
                        f"TSK-{number:04d} {title}",
                        client,
                        f"{due:%d %b %Y}",
                        app_url(link_app, f"/tasks?task={task_id}"),
                    ],
                    user_id=person,
                    once_key=f"wa-due:{task_id}:{person}:{today}",
                )
            mail_service.system(
                company_id,
                [assignee],
                f"{label}: TSK-{number:04d} {title}",
                "\n".join(
                    [
                        f"{'This task was due on' if late else 'This task is due on'} {due:%A %d %b %Y}.",
                        "Submit it for review when it is ready, or tell the admin if it needs more time.",
                        "",
                        f"Task: TSK-{number:04d} · {title}",
                        f"Client: {client}",
                    ]
                ),
                f"/tasks?task={task_id}",
                "REMINDER",
            )
        admins = notification_service.admins(company_id)
        for row in _overdue_invoices(company_id, today):
            invoice_id, prefix, number, client_id, due, currency, balance, client = row
            days = (today - due).days
            if days not in OVERDUE_DAYS or Decimal(balance) <= 0:
                continue
            if not _first(f"invoice:{invoice_id}:{days}", 3 * DAY):
                continue
            code = f"{prefix}-{number:04d}"
            amount = money_text(Decimal(balance), currency)
            from app.repositories.invoice_repository import InvoiceRepository

            invoices = InvoiceRepository()
            deliver(
                company_id,
                to_email=invoices.client_login_email(company_id, client_id),
                user_id=None,
                subject=f"Reminder: invoice {code} is {days} {'day' if days == 1 else 'days'} overdue",
                title=f"Invoice {code} is overdue",
                lines=[
                    f"Hello {client}, invoice {code} was due on {due:%d %b %Y}. "
                    f"{amount} is still to be paid.",
                    "If you have already paid, thank you, and please ignore this reminder.",
                ],
                rows=[("Invoice", code), ("Due on", f"{due:%d %b %Y}"), ("Balance due", amount)],
                action_label="View invoice",
                action_url=app_url("CLIENT", "/billing"),
                company_name=invoices.company_profile(company_id).name,
                mailbox_user=notification_service.client_user(company_id, client_id),
            )
            whatsapp_service.send_template(
                company_id,
                "invoice_overdue",
                [client, code, f"{due:%d %b %Y}", amount, app_url("CLIENT", "/billing")],
                user_id=notification_service.client_user(company_id, client_id),
                once_key=f"wa-invoice-overdue:{invoice_id}:{days}",
            )
            notification_service.notify(
                company_id,
                [notification_service.client_user(company_id, client_id)],
                "invoice.overdue",
                f"Invoice {code} is overdue",
                f"{amount} was due on {due:%d %b %Y}.",
                "/billing",
                {"invoice_id": str(invoice_id)},
            )
            mail_service.system(
                company_id,
                admins,
                f"Overdue reminder sent: {code} · {client}",
                f"{client} was reminded that {amount} on {code} is {days} days overdue.",
                f"/invoices?invoice={invoice_id}",
                "INVOICE",
            )
        # One nightly commission summary per manager (owner request 2026-12-08).
        if local.hour >= COMMISSION_SUMMARY_HOUR and _first(
            f"commission-summary:{company_id}:{today}", 2 * DAY
        ):
            for manager, name, currency, count, amount, month in _commission_today(
                company_id, tz, today
            ):
                whatsapp_service.send_template(
                    company_id,
                    "commission_summary",
                    [
                        name,
                        money_text(Decimal(amount), currency),
                        count,
                        money_text(Decimal(month), currency),
                    ],
                    user_id=manager,
                    once_key=f"wa-commission:{manager}:{today}",
                )


def _loop(stop: threading.Event) -> None:
    from app.services.media_retention import purge_expired_media

    while not stop.wait(30 if not stop.is_set() else 0):
        try:
            if _first("media-retention", CHECK_SECONDS - 60):
                purge_expired_media()
        except Exception:  # noqa: BLE001 - retry on the next check
            logger.warning("Media retention check failed", exc_info=True)
        try:
            if _first("lock", CHECK_SECONDS - 60):
                run_once()
        except Exception:  # noqa: BLE001 - try again at the next check
            logger.warning("Reminder check failed", exc_info=True)
        stop.wait(CHECK_SECONDS)


MAIL_CHECK_SECONDS = 20


def _mail_loop(stop: threading.Event) -> None:
    """Scheduled mail goes out within about 20 seconds of its time. The release is one atomic
    UPDATE ... RETURNING, so several workers never send the same mail twice."""
    from app.services.agenda_service import agenda_service
    from app.services.mail_service import mail_service

    while not stop.wait(MAIL_CHECK_SECONDS):
        try:
            mail_service.release_due()
        except Exception:  # noqa: BLE001 - try again at the next check
            logger.warning("Scheduled mail check failed", exc_info=True)
        try:
            # Calendar alerts, 10 minutes before and at the start (claimed atomically too).
            agenda_service.run_alerts()
        except Exception:  # noqa: BLE001
            logger.warning("Calendar alert check failed", exc_info=True)
        try:
            # A client's calendar item that has no task yet gets one (one worker at a time).
            if _first("calendar-catchup", MAIL_CHECK_SECONDS * 3):
                from app.services.calendar_service import calendar_service

                calendar_service.open_missing_tickets()
        except Exception:  # noqa: BLE001
            logger.warning("Calendar task catch-up failed", exc_info=True)


_stop = threading.Event()


WHATSAPP_CHECK_SECONDS = 15


def _whatsapp_loop(stop: threading.Event) -> None:
    """Queued WhatsApp messages (quiet hours, retries) go out within about 15 seconds of their
    time; the claim is atomic (SKIP LOCKED), so several workers never send one twice."""
    from app.core.settings import settings
    from app.services.task_review_service import task_review_service
    from app.services.whatsapp_service import quiet_delay, whatsapp_service

    checks = 0
    while not stop.wait(WHATSAPP_CHECK_SECONDS):
        try:
            whatsapp_service.release_due()
        except Exception:  # noqa: BLE001 - try again at the next check
            logger.warning("WhatsApp queue check failed", exc_info=True)
        checks += 1
        if checks % 4:
            continue
        # About once a minute: the one reminder to clients 30 minutes after a submission they
        # have not answered (owner decision 2026-12-08). Companies in quiet hours wait.
        try:
            quiet: set[UUID] = set()
            for company_id, tz in _companies():
                try:
                    zone = ZoneInfo(tz)
                except Exception:  # noqa: BLE001
                    zone = ZoneInfo("UTC")
                if quiet_delay(
                    datetime.now(zone),
                    settings.whatsapp_quiet_start_hour,
                    settings.whatsapp_quiet_end_hour,
                ):
                    quiet.add(company_id)
            task_review_service.send_review_reminders(quiet)
        except Exception:  # noqa: BLE001
            logger.warning("Client review reminders failed", exc_info=True)


def start() -> None:
    threading.Thread(target=_whatsapp_loop, args=(_stop,), name="whatsapp", daemon=True).start()
    threading.Thread(target=_loop, args=(_stop,), name="reminders", daemon=True).start()
    threading.Thread(target=_mail_loop, args=(_stop,), name="mail-schedule", daemon=True).start()
    threading.Thread(
        target=application_mail_service.run, args=(_stop,), name="careers-mail", daemon=True
    ).start()


def stop() -> None:
    _stop.set()
