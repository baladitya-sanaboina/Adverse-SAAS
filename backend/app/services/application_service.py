import re
from decimal import Decimal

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
from app.services.authentication_service import AuthenticationError

APPLICATION_ADMIN_EMAIL = "admin@adverseindia.com"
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
    ):
        self.repository = repository or ApplicationRepository()
        self.users = users or AuthenticationRepository()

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
            return self.repository.create(
                owner.company_id,
                submission.submission_id,
                submission.model_dump(exclude={"submission_id"}, mode="json"),
                _salary_amount(submission.rate),
            )
        except SubmissionConflict as error:
            raise AuthenticationError(
                409,
                "APPLICATION_ANSWERS_CHANGED",
                "These answers differ from the previous submission. Please try again.",
            ) from error

    def list_for_admin(self, context: AuthContext, filters: ApplicationFilters) -> ApplicationList:
        if context.role == "COMPANY_ADMIN" and context.company_id is not None:
            owner = self.users.find_user_by_id(context.user_id)
            if (
                owner is not None
                and owner.email.lower() == APPLICATION_ADMIN_EMAIL
                and owner.company_id == context.company_id
            ):
                return self.repository.list(context.company_id, filters)
        raise AuthenticationError(
            403,
            "APPLICATIONS_ACCESS_REQUIRED",
            "This account cannot view job applications.",
        )


application_service = ApplicationService()
