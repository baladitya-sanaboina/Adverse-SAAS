import re
from collections.abc import Callable
from decimal import Decimal
from uuid import UUID

from app.repositories.application_repository import ApplicationRepository, SubmissionConflict
from app.repositories.authentication_repository import AuthenticationRepository
from app.schemas.applications import (
    MAX_SALARY_AMOUNT,
    ApplicationFilters,
    ApplicationList,
    ApplicationReceipt,
    VideoEditorSubmission,
)
from app.schemas.authentication import AuthContext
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
        try:
            receipt, message_id = self.repository.create(
                owner.company_id,
                submission.submission_id,
                submission.model_dump(exclude={"submission_id"}, mode="json"),
                _salary_amount(submission.rate),
                owner.id,
            )
        except SubmissionConflict as error:
            raise AuthenticationError(
                409,
                "APPLICATION_ANSWERS_CHANGED",
                "These answers differ from the previous submission. Please try again.",
            ) from error
        if message_id is not None:
            realtime.publish(
                [owner.id],
                "mail.new",
                {
                    "message_id": str(message_id),
                    "subject": f"New Video Editor application · {receipt.reference}",
                    "title": "New mail from Adverse",
                },
            )
        return receipt

    def list_for_admin(self, context: AuthContext, filters: ApplicationFilters) -> ApplicationList:
        return self.repository.list(self._admin_company(context), filters)

    def delete_for_admin(self, context: AuthContext, application_id: UUID) -> None:
        self.repository.delete(self._admin_company(context), application_id)

    # A manager or employee the Admin gave Applications to in Access Control (2026-12-08).

    def list_for_staff(self, context: AuthContext, filters: ApplicationFilters) -> ApplicationList:
        return self.repository.list(self._staff_company(context, ("VIEW", "MANAGE")), filters)

    def delete_for_staff(self, context: AuthContext, application_id: UUID) -> None:
        self.repository.delete(self._staff_company(context, ("MANAGE",)), application_id)

    def _staff_company(self, context: AuthContext, levels: tuple[str, ...]) -> UUID:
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
            "Applications are not turned on for you. Ask your admin if you need them.",
        )

    def _level(self, context: AuthContext) -> str:
        if self.access is not None:
            return self.access(context)
        from app.services.access_control_service import access_control_service

        return access_control_service.values(context).get(STAFF_ACCESS_KEY, "NONE")

    def _admin_company(self, context: AuthContext) -> UUID:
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
