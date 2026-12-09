import unittest
from datetime import datetime, timezone
from unittest.mock import create_autospec
from uuid import uuid4

from pydantic import ValidationError

from app.repositories.application_repository import ApplicationRepository
from app.repositories.authentication_repository import (
    AuthenticationRepository,
    AuthenticationUserRecord,
)
from app.schemas.applications import ApplicationFilters, ApplicationList, ApplicationStageUpdate
from app.schemas.authentication import AuthContext
from app.services.application_service import APPLICATION_ADMIN_EMAIL, ApplicationService
from app.services.authentication_service import AuthenticationError


class ApplicationFilterTests(unittest.TestCase):
    def test_accepts_a_salary_range_and_unanswered_setup(self):
        filters = ApplicationFilters(
            salary_min=0, salary_max=20000, setup="Unanswered", lang=" తెలుగు "
        )
        self.assertEqual((filters.salary_min, filters.salary_max), (0, 20000))
        self.assertEqual(filters.setup, "Unanswered")
        self.assertEqual(filters.lang, "తెలుగు")

    def test_rejects_reversed_salary_range(self):
        with self.assertRaisesRegex(ValidationError, "minimum salary"):
            ApplicationFilters(salary_min=30000, salary_max=20000)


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

    def test_only_the_named_admin_can_delete_an_application_in_their_company(self):
        application_id = uuid4()
        owner = self.context(APPLICATION_ADMIN_EMAIL, "COMPANY_ADMIN")
        self.service.delete_for_admin(owner, application_id)

        other_admin = self.context("other-admin@adverseindia.com", "COMPANY_ADMIN")
        with self.assertRaises(AuthenticationError) as error:
            self.service.delete_for_admin(other_admin, application_id)
        self.assertEqual(error.exception.status_code, 403)
        self.repository.delete.assert_called_once_with(self.company_id, application_id)

    def test_stage_update_distinguishes_missing_application_from_stale_stage(self):
        context = self.context(APPLICATION_ADMIN_EMAIL, "COMPANY_ADMIN")
        application_id = uuid4()
        update = ApplicationStageUpdate(stage="INTERVIEW", expected_stage="SHORTLISTED")
        self.repository.update_stage.return_value = None
        with self.assertRaises(AuthenticationError) as error:
            self.service.update_stage_for_admin(context, application_id, update)
        self.assertEqual(error.exception.status_code, 409)
        self.repository.get.return_value = None
        with self.assertRaises(AuthenticationError) as error:
            self.service.update_stage_for_admin(context, application_id, update)
        self.assertEqual(error.exception.status_code, 404)


class StaffApplicationAccessTests(unittest.TestCase):
    """Managers and employees get Applications only through Access Control (2026-12-08)."""

    def setUp(self):
        self.repository = create_autospec(ApplicationRepository)
        self.users = create_autospec(AuthenticationRepository)
        self.level = "NONE"
        self.service = ApplicationService(self.repository, self.users, lambda _: self.level)
        self.company_id = uuid4()
        owner = create_autospec(AuthenticationUserRecord, instance=True)
        owner.company_id = self.company_id
        self.users.find_user_by_email.return_value = owner

    def context(self, role: str, company_id=None) -> AuthContext:
        now = datetime.now(timezone.utc)
        return AuthContext(
            user_id=uuid4(),
            role=role,
            company_id=company_id or self.company_id,
            user_type="company",
            session_id=uuid4(),
            issued_at=now,
            expires_at=now,
        )

    def test_off_by_default(self):
        for role in ("COMPANY_MANAGER", "COMPANY_EMPLOYEE"):
            with self.assertRaises(AuthenticationError) as error:
                self.service.list_for_staff(self.context(role), ApplicationFilters())
            self.assertEqual(error.exception.status_code, 403)
        self.repository.list.assert_not_called()

    def test_view_reads_but_cannot_delete(self):
        self.level = "VIEW"
        context = self.context("COMPANY_EMPLOYEE")
        self.service.list_for_staff(context, ApplicationFilters())
        with self.assertRaises(AuthenticationError):
            self.service.delete_for_staff(context, uuid4())
        self.repository.delete.assert_not_called()

    def test_manage_deletes_in_own_company_only(self):
        self.level = "MANAGE"
        application_id = uuid4()
        self.service.delete_for_staff(self.context("COMPANY_MANAGER"), application_id)
        self.repository.delete.assert_called_once_with(self.company_id, application_id)
        with self.assertRaises(AuthenticationError):
            self.service.delete_for_staff(self.context("COMPANY_MANAGER", uuid4()), application_id)
        with self.assertRaises(AuthenticationError):
            self.service.list_for_staff(self.context("COMPANY_CLIENT"), ApplicationFilters())

    def test_hiring_stage_write_requires_manage_in_the_same_company(self):
        application_id = uuid4()
        update = ApplicationStageUpdate(stage="SHORTLISTED", expected_stage="NEW")
        self.level = "VIEW"
        with self.assertRaises(AuthenticationError) as error:
            self.service.update_stage_for_staff(
                self.context("COMPANY_EMPLOYEE"), application_id, update
            )
        self.assertEqual(error.exception.status_code, 403)
        self.level = "MANAGE"
        with self.assertRaises(AuthenticationError) as error:
            self.service.update_stage_for_staff(
                self.context("COMPANY_MANAGER", uuid4()), application_id, update
            )
        self.assertEqual(error.exception.status_code, 403)
        self.repository.update_stage.assert_not_called()
        self.service.update_stage_for_staff(self.context("COMPANY_MANAGER"), application_id, update)
        self.repository.update_stage.assert_called_once_with(
            self.company_id, application_id, update
        )
