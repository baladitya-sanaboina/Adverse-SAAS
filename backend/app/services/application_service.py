import re
from collections.abc import Callable
from decimal import Decimal
from uuid import UUID

from app.repositories.application_repository import (
    ApplicationRepository,
    OpeningUnavailable,
    SubmissionConflict,
)
from app.repositories.authentication_repository import (
    AuthenticationRepository,
    AuthenticationUserRecord,
)
from app.schemas.applications import (
    MAX_SALARY_AMOUNT,
    ApplicationFilters,
    ApplicationList,
    ApplicationReceipt,
    ApplicationStageUpdate,
    CareerApplicationSubmission,
    HiringApplication,
    VideoEditorSubmission,
)
from app.schemas.authentication import AuthContext
from app.schemas.careers import ApplicationForm
from app.services import realtime
from app.services.authentication_service import AuthenticationError

APPLICATION_ADMIN_EMAIL = "admin@adverseindia.com"
STAFF_ROLES = ("COMPANY_MANAGER", "COMPANY_EMPLOYEE")
STAFF_ACCESS_KEY = "feature.applications"
_SALARY = re.compile(
    r"(?:₹\s*|(?:INR|Rs\.?)\s*)?"
    r"(?P<amount>[0-9]{1,10}|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})"
    r"(?P<decimal>\.[0-9]{1,2})?\s*(?P<thousands>k)?"
    r"\s*(?:/-\s*)?(?:per month|/\s*mo(?:nth)?|monthly)?",
    re.IGNORECASE,
)


def _salary_amount(answer: str) -> int | None:
    match = _SALARY.fullmatch(answer.strip())
    if match is None:
        return None
    amount = Decimal(match["amount"].replace(",", "") + (match["decimal"] or ""))
    if match["thousands"]:
        if "," in match["amount"]:
            return None
        amount *= 1000
    if amount > MAX_SALARY_AMOUNT or amount != amount.to_integral_value():
        return None
    return int(amount)


class ApplicationService:
    def __init__(
        self,
        repository: ApplicationRepository | None = None,
        users: AuthenticationRepository | None = None,
        access: Callable[[AuthContext], str] | None = None,
    ):
        self.repository = repository or ApplicationRepository()
        self.users = users or AuthenticationRepository()
        # The person's Applications level; tests pass their own.
        self.access = access

    def submit(self, submission: VideoEditorSubmission) -> ApplicationReceipt:
        return self._submit(submission)

    def submit_for_opening(
        self, opening_id: UUID, submission: CareerApplicationSubmission
    ) -> ApplicationReceipt:
        return self._submit(submission, opening_id)

    def hiring_owner(self) -> tuple[AuthenticationUserRecord, UUID]:
        owner = self.users.find_user_by_email(APPLICATION_ADMIN_EMAIL)
        if (
            owner is None
            or owner.role != "COMPANY_ADMIN"
            or owner.company_id is None
            or owner.status != "ACTIVE"
            or owner.role_status != "ACTIVE"
            or owner.company_status != "ACTIVE"
        ):
            raise AuthenticationError(
                503,
                "APPLICATION_INTAKE_UNAVAILABLE",
                "Applications are temporarily unavailable. Please try again later.",
            )
        return owner, owner.company_id

    def _submit(
        self,
        submission: VideoEditorSubmission | CareerApplicationSubmission,
        opening_id: UUID | None = None,
    ) -> ApplicationReceipt:
        owner, company_id = self.hiring_owner()
        application_form: ApplicationForm = "standard"
        salary_amount = None
        if isinstance(submission, VideoEditorSubmission):
            application_form = "video_editor"
            salary_amount = _salary_amount(submission.rate)
        try:
            receipt, message_id, notice = self.repository.create(
                company_id,
                submission.submission_id,
                submission.model_dump(exclude={"submission_id"}, mode="json"),
                salary_amount,
                owner.id,
                opening_id,
                application_form,
            )
        except OpeningUnavailable as error:
            raise AuthenticationError(
                410,
                "CAREER_OPENING_UNAVAILABLE",
                "This opening is no longer accepting applications.",
            ) from error
        except SubmissionConflict as error:
            raise AuthenticationError(
                409,
                "APPLICATION_ANSWERS_CHANGED",
                "These answers differ from the previous submission. Please try again.",
            ) from error
        if message_id is not None and notice is not None:
            realtime.publish(
                [owner.id],
                "mail.new",
                {
                    "message_id": str(message_id),
                    "subject": notice.subject,
                    "title": "New mail from Adverse",
                },
            )
        return receipt

    def list_for_admin(self, context: AuthContext, filters: ApplicationFilters) -> ApplicationList:
        return self.repository.list(self.admin_company(context), filters)

    def get_for_admin(self, context: AuthContext, application_id: UUID) -> HiringApplication:
        return self._get(self.admin_company(context), application_id)

    def update_stage_for_admin(
        self, context: AuthContext, application_id: UUID, update: ApplicationStageUpdate
    ) -> HiringApplication:
        return self._update_stage(self.admin_company(context), application_id, update)

    def delete_for_admin(self, context: AuthContext, application_id: UUID) -> None:
        self.repository.delete(self.admin_company(context), application_id)

    # A manager or employee the Admin gave Applications to in Access Control (2026-12-08).

    def list_for_staff(self, context: AuthContext, filters: ApplicationFilters) -> ApplicationList:
        return self.repository.list(self.staff_company(context, ("VIEW", "MANAGE")), filters)

    def update_stage_for_staff(
        self, context: AuthContext, application_id: UUID, update: ApplicationStageUpdate
    ) -> HiringApplication:
        return self._update_stage(self.staff_company(context, ("MANAGE",)), application_id, update)

    def delete_for_staff(self, context: AuthContext, application_id: UUID) -> None:
        self.repository.delete(self.staff_company(context, ("MANAGE",)), application_id)

    def _get(self, company_id: UUID, application_id: UUID) -> HiringApplication:
        application = self.repository.get(company_id, application_id)
        if application is None:
            raise AuthenticationError(404, "APPLICATION_NOT_FOUND", "Application not found.")
        return application

    def _update_stage(
        self, company_id: UUID, application_id: UUID, update: ApplicationStageUpdate
    ) -> HiringApplication:
        updated = self.repository.update_stage(company_id, application_id, update)
        if updated is not None:
            return updated
        self._get(company_id, application_id)
        raise AuthenticationError(
            409,
            "APPLICATION_STAGE_CHANGED",
            "The stage changed while you were viewing it. Try again.",
        )

    def staff_company(self, context: AuthContext, levels: tuple[str, ...]) -> UUID:
        owner = self.users.find_user_by_email(APPLICATION_ADMIN_EMAIL)
        if (
            context.role in STAFF_ROLES
            and context.company_id is not None
            and owner is not None
            and owner.company_id == context.company_id
            and self._level(context) in levels
        ):
            return context.company_id
        raise AuthenticationError(
            403,
            "APPLICATIONS_ACCESS_REQUIRED",
            "You do not have permission to access Careers.",
        )

    def _level(self, context: AuthContext) -> str:
        if self.access is not None:
            return self.access(context)
        from app.services.access_control_service import access_control_service

        return access_control_service.values(context).get(STAFF_ACCESS_KEY, "NONE")

    def admin_company(self, context: AuthContext) -> UUID:
        if context.role == "COMPANY_ADMIN" and context.company_id is not None:
            owner = self.users.find_user_by_id(context.user_id)
            if (
                owner is not None
                and owner.email.lower() == APPLICATION_ADMIN_EMAIL
                and owner.company_id == context.company_id
            ):
                return context.company_id
        raise AuthenticationError(
            403,
            "APPLICATIONS_ACCESS_REQUIRED",
            "This account cannot manage job applications.",
        )


application_service = ApplicationService()
