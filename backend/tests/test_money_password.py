"""The "Show amounts" password (owner request 2026-12-02): checked by the server, 3422 until it is
changed, and changed only after the Admin confirms their login password."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from app.api import money_password
from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError
from app.services.password_service import hash_password, verify_password


class FakeCursor:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store
        self.row: Any = None

    def execute(self, sql: str, params: tuple[Any, ...]) -> None:
        if sql.startswith("SELECT money_password_hash"):
            self.row = (self.store.get("money"),)
        elif sql.startswith("SELECT password_hash"):
            self.row = (self.store["login"],)
        elif sql.startswith("UPDATE companies"):
            self.store["money"] = params[0]

    def fetchone(self) -> Any:
        return self.row


class FakePool:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store

    @contextmanager
    def connection(self, timeout: int = 3) -> Any:
        cursor = FakeCursor(self.store)

        class Connection:
            @contextmanager
            def cursor(self) -> Any:
                yield cursor

        yield Connection()


def admin(role: str = "COMPANY_ADMIN") -> AuthContext:
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    return AuthContext(
        user_id=uuid4(),
        role=role,
        company_id=uuid4(),
        user_type="company",
        session_id=uuid4(),
        issued_at=now,
        expires_at=now,
    )


class MoneyPasswordTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store: dict[str, Any] = {"login": hash_password("Login!Pass1")}
        pool = patch.object(money_password, "database_pool", FakePool(self.store))
        pool.start()
        self.addCleanup(pool.stop)

    def check(self, value: str) -> bool:
        return money_password.check(money_password.MoneyPasswordCheck(password=value), admin()).ok

    def test_3422_until_changed_then_the_new_one(self) -> None:
        self.assertTrue(self.check("3422"))
        self.assertFalse(self.check("1234"))
        money_password.change(
            money_password.MoneyPasswordChange(admin_password="Login!Pass1", new_password="7788"),
            admin(),
        )
        self.assertTrue(verify_password("7788", self.store["money"]))
        self.assertTrue(self.check("7788"))
        self.assertFalse(self.check("3422"))

    def test_needs_the_admins_login_password_and_the_admin(self) -> None:
        with self.assertRaises(AuthenticationError) as wrong:
            money_password.change(
                money_password.MoneyPasswordChange(admin_password="nope", new_password="7788"),
                admin(),
            )
        self.assertEqual(wrong.exception.code, "ADMIN_PASSWORD_WRONG")
        self.assertNotIn("money", self.store)
        with self.assertRaises(AuthenticationError) as manager:
            money_password.check(
                money_password.MoneyPasswordCheck(password="3422"), admin("COMPANY_MANAGER")
            )
        self.assertEqual(manager.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
