import unittest
from datetime import datetime, timezone
from unittest.mock import create_autospec
from uuid import uuid4

from app.repositories.application_repository import ApplicationRepository
from app.repositories.authentication_repository import (
    AuthenticationRepository,
    AuthenticationUserRecord,
)
from app.schemas.applications import ApplicationFilters, ApplicationList
from app.schemas.authentication import AuthContext
from app.services.application_service import APPLICATION_ADMIN_EMAIL, ApplicationService
from app.services.authentication_service import AuthenticationError


class ApplicationAccessTests(unittest.TestCase):
    def setUp(self):
        self.repository = create_autospec(ApplicationRepository)
        self.users = create_autospec(AuthenticationRepository)
        self.service = ApplicationService(self.repository, self.users)
        self.company_id = uuid4()
        self.filters = ApplicationFilters()

    def context(self, email: str, role: str) -> AuthContext:
        user_id = uuid4()
        now = datetime.now(timezone.utc)
        self.users.find_user_by_id.return_value = AuthenticationUserRecord(
            id=user_id,
            name="Test User",
            email=email,
            password_hash="unused",
            status="ACTIVE",
            role=role,
            role_status="ACTIVE",
            company_id=self.company_id,
            company_name="Adverse Test",
            company_code="ADVERSETEST",
            company_status="ACTIVE",
            failed_login_attempts=0,
            locked_until=None,
        )
        return AuthContext(
            user_id=user_id,
            role=role,
            company_id=self.company_id,
            user_type="company",
            session_id=uuid4(),
            issued_at=now,
            expires_at=now,
        )

    def test_the_named_admin_reads_applications_for_their_company(self):
        context = self.context(APPLICATION_ADMIN_EMAIL, "COMPANY_ADMIN")
        expected = ApplicationList(items=[], total=0, page=1, page_size=25)
        self.repository.list.return_value = expected

        self.assertIs(self.service.list_for_admin(context, self.filters), expected)
        self.repository.list.assert_called_once_with(self.company_id, self.filters)

    def test_other_admins_and_non_admin_roles_cannot_read_applications(self):
        for email, role in (
            ("another-admin@adverseindia.com", "COMPANY_ADMIN"),
            (APPLICATION_ADMIN_EMAIL, "COMPANY_MANAGER"),
            (APPLICATION_ADMIN_EMAIL, "COMPANY_EMPLOYEE"),
            (APPLICATION_ADMIN_EMAIL, "COMPANY_CLIENT"),
        ):
            with self.subTest(email=email, role=role):
                with self.assertRaises(AuthenticationError) as error:
                    self.service.list_for_admin(self.context(email, role), self.filters)
                self.assertEqual(error.exception.status_code, 403)

        self.repository.list.assert_not_called()
