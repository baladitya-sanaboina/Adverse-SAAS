import logging
from email.message import EmailMessage
from threading import Event

from app.repositories.application_repository import ApplicationNotice, ApplicationRepository
from app.services.email_service import email_service
from app.services.mail_templates import render_mail
from app.services.outbound_mail import app_url

CAREERS_EMAIL = "adversecareers@gmail.com"
CHECK_SECONDS = 10
logger = logging.getLogger(__name__)


def send_notice(notice: ApplicationNotice) -> bool:
    link = app_url("ADMIN", notice.link)
    message = EmailMessage()
    message["To"] = CAREERS_EMAIL
    message["Subject"] = notice.subject
    message["Message-ID"] = f"<video-editor-application-{notice.application_id}@adverseindia.com>"
    message.set_content(
        f"{notice.summary}\n\nReference: {notice.reference}\n\nView application: {link}"
    )
    message.add_alternative(
        render_mail(
            title="New Video Editor application",
            eyebrow="Hiring",
            lines=[notice.summary],
            rows=[("Reference", notice.reference)],
            action_label="View application",
            action_url=link,
        ),
        subtype="html",
    )
    return email_service._send(message)


def run(stop: Event) -> None:
    repository = ApplicationRepository()
    while not stop.is_set():
        try:
            while not stop.is_set() and repository.deliver_next_careers_email(send_notice):
                pass
        except Exception:
            logger.warning("Careers email check failed", exc_info=True)
        stop.wait(CHECK_SECONDS)
