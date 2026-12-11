"""Expenses (owner request 2026-12-11): Admin only, apart from payments, bills up to 5 x 10 MB."""

from __future__ import annotations

import io
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import UploadFile

from app.repositories.expense_repository import ExpenseImageRow, ExpenseRow, ExpenseTotals
from app.schemas.authentication import AuthContext
from app.schemas.expenses import ExpenseUpdate
from app.services import access_catalog
from app.services.authentication_service import AuthenticationError
from app.services.expense_service import ExpenseService, sniff_type
from app.services.task_file_storage import TaskFileStorage

COMPANY = uuid4()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"\x00" * 32


def context(role: str) -> AuthContext:
    now = datetime.now(UTC)
    return AuthContext(
        user_id=uuid4(),
        role=role,
        company_id=COMPANY,
        user_type="company",
        session_id=uuid4(),
        issued_at=now,
        expires_at=now,
    )


def upload(name: str, content: bytes) -> UploadFile:
    return UploadFile(io.BytesIO(content), filename=name)


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[UUID, ExpenseRow] = {}
        self.pictures: list[ExpenseImageRow] = []

    def settings(self, company_id: UUID) -> tuple[str, str]:
        return "INR", "Asia/Kolkata"

    def find(
        self, company_id: UUID, start: date | None, end: date | None, search: str
    ) -> list[ExpenseRow]:
        rows = [
            row
            for row in self.rows.values()
            if (start is None or start <= row.spent_on < (end or date.max))
            and search.lower() in row.cause.lower()
        ]
        return sorted(rows, key=lambda row: row.spent_on, reverse=True)

    def get(self, company_id: UUID, expense_id: UUID) -> ExpenseRow | None:
        return self.rows.get(expense_id)

    def totals(self, company_id: UUID, start: date, end: date, year: int) -> ExpenseTotals:
        rows = list(self.rows.values())
        month = [row for row in rows if start <= row.spent_on < end]
        return ExpenseTotals(
            sum((row.amount for row in month), Decimal("0")),
            len(month),
            sum((row.amount for row in rows if row.spent_on.year == year), Decimal("0")),
            sum((row.amount for row in rows), Decimal("0")),
        )

    def images(self, company_id: UUID, ids: list[UUID]) -> list[ExpenseImageRow]:
        return [image for image in self.pictures if image.expense_id in ids]

    def create(self, company_id: UUID, actor_id: UUID, *values: Any) -> UUID:
        spent_on, cause, amount, currency = values
        expense_id = uuid4()
        now = datetime.now(UTC)
        self.rows[expense_id] = ExpenseRow(
            expense_id, spent_on, cause, amount, currency, "Admin", now, now
        )
        return expense_id

    def update(self, company_id: UUID, expense_id: UUID, *values: Any) -> bool:
        spent_on, cause, amount = values
        row = self.rows.get(expense_id)
        if row is None:
            return False
        self.rows[expense_id] = ExpenseRow(
            row.id, spent_on, cause, amount, row.currency, "Admin", row.created_at, row.updated_at
        )
        return True

    def add_image(self, company_id: UUID, expense_id: UUID, actor_id: UUID, *values: Any) -> bool:
        file_name, storage_path, mime_type, size, limit = values
        if expense_id not in self.rows or len(self.images(company_id, [expense_id])) >= limit:
            return False
        self.pictures.append(
            ExpenseImageRow(
                uuid4(),
                expense_id,
                file_name,
                storage_path,
                mime_type,
                size,
                datetime.now(UTC),
            )
        )
        return True

    def delete_image(
        self, company_id: UUID, expense_id: UUID, image_id: UUID
    ) -> ExpenseImageRow | None:
        for image in self.pictures:
            if image.id == image_id and image.expense_id == expense_id:
                self.pictures.remove(image)
                return image
        return None

    def delete(self, company_id: UUID, expense_id: UUID) -> list[str] | None:
        if self.rows.pop(expense_id, None) is None:
            return None
        paths = [image.storage_path for image in self.pictures if image.expense_id == expense_id]
        self.pictures = [image for image in self.pictures if image.expense_id != expense_id]
        return paths


class ExpenseServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.repository = FakeRepository()
        self.level = "NONE"
        self.service = ExpenseService(
            repository=self.repository,  # type: ignore[arg-type]
            storage=TaskFileStorage(self.root, 64),
            access=lambda _context: self.level,
            today=lambda _zone: date(2026, 12, 11),
        )
        self.admin = context("COMPANY_ADMIN")

    def tearDown(self) -> None:
        self.folder.cleanup()

    def files_on_disk(self) -> list[Path]:
        return [path for path in self.root.rglob("*") if path.is_file()]

    def add(
        self,
        cause: str = "Office tea",
        amount: str = "250.50",
        spent_on: date = date(2026, 12, 5),
        files: list[UploadFile] | None = None,
    ) -> UUID:
        item = self.service.create(
            self.admin,
            staff=False,
            spent_on=spent_on,
            cause=cause,
            amount=Decimal(amount),
            files=files or [],
        )
        return item.id

    def test_admin_adds_expense_with_bills_and_sees_totals(self) -> None:
        self.add(files=[upload("bill.png", PNG), upload("receipt.pdf", PDF)])
        self.add("Camera repair", "1000", spent_on=date(2026, 11, 20))
        listing = self.service.expenses(self.admin, staff=False, month=None)
        self.assertEqual(listing.summary.month, "2026-12")
        self.assertEqual([item.cause for item in listing.items], ["Office tea"])
        self.assertEqual(listing.shown_total, Decimal("250.50"))
        self.assertEqual(listing.summary.month_total, Decimal("250.50"))
        self.assertEqual(listing.summary.year_total, Decimal("1250.50"))
        self.assertEqual(listing.summary.all_total, Decimal("1250.50"))
        images = listing.items[0].images
        self.assertEqual([image.mime_type for image in images], ["image/png", "application/pdf"])
        self.assertEqual([image.is_image for image in images], [True, False])
        self.assertTrue(listing.can_edit)
        everything = self.service.expenses(self.admin, staff=False, month="all", search="camera")
        self.assertEqual([item.cause for item in everything.items], ["Camera repair"])

    def test_bills_are_checked_by_their_bytes(self) -> None:
        with self.assertRaises(AuthenticationError) as caught:
            self.add(files=[upload("bill.png", PNG), upload("evil.png", b"<svg onload=x>")])
        self.assertEqual(caught.exception.status_code, 415)
        self.assertEqual(self.repository.rows, {})
        self.assertEqual(self.files_on_disk(), [])
        # The stored type comes from the bytes, not the name.
        expense = self.add(files=[upload("photo.pdf", JPG)])
        self.assertEqual(self.repository.images(COMPANY, [expense])[0].mime_type, "image/jpeg")

    def test_images_are_limited_to_five_and_size(self) -> None:
        with self.assertRaises(AuthenticationError) as caught:
            self.add(files=[upload(f"{n}.png", PNG) for n in range(6)])
        self.assertEqual(caught.exception.code, "TOO_MANY_IMAGES")
        expense = self.add(files=[upload(f"{n}.png", PNG) for n in range(4)])
        self.service.add_images(
            self.admin, staff=False, expense_id=expense, files=[upload("5.png", PNG)]
        )
        with self.assertRaises(AuthenticationError):
            self.service.add_images(
                self.admin, staff=False, expense_id=expense, files=[upload("6.png", PNG)]
            )
        with self.assertRaises(AuthenticationError) as big:
            self.add(files=[upload("big.png", PNG + b"\x00" * 100)])
        self.assertEqual(big.exception.status_code, 413)
        self.assertEqual(len(self.files_on_disk()), 5)

    def test_edit_and_delete_remove_files(self) -> None:
        expense = self.add(files=[upload("a.png", PNG), upload("b.png", PNG)])
        updated = self.service.update(
            self.admin,
            staff=False,
            expense_id=expense,
            request=ExpenseUpdate(
                spent_on=date(2026, 12, 6), cause="  Tea   and snacks ", amount=Decimal("300")
            ),
        )
        self.assertEqual((updated.cause, updated.amount), ("Tea and snacks", Decimal("300")))
        first = updated.images[0].id
        left = self.service.delete_image(
            self.admin, staff=False, expense_id=expense, image_id=first
        )
        self.assertEqual(len(left.images), 1)
        self.assertEqual(len(self.files_on_disk()), 1)
        self.service.delete(self.admin, staff=False, expense_id=expense)
        self.assertEqual(self.files_on_disk(), [])
        with self.assertRaises(AuthenticationError) as caught:
            self.service.delete(self.admin, staff=False, expense_id=expense)
        self.assertEqual(caught.exception.status_code, 404)

    def test_bad_values_are_refused(self) -> None:
        for cause, amount in (("   ", "10"), ("Tea", "0"), ("Tea", "-5"), ("Tea", "1.234")):
            with self.assertRaises(AuthenticationError) as caught:
                self.add(cause, amount)
            self.assertEqual(caught.exception.status_code, 422)
        with self.assertRaises(AuthenticationError):
            self.service.expenses(self.admin, staff=False, month="2026-13")

    def test_staff_have_no_access_until_given(self) -> None:
        self.add()
        for role in ("COMPANY_MANAGER", "COMPANY_EMPLOYEE"):
            person = context(role)
            self.level = "NONE"
            with self.assertRaises(AuthenticationError) as caught:
                self.service.expenses(person, staff=True, month=None)
            self.assertEqual(caught.exception.status_code, 403)
            self.level = "VIEW"
            listing = self.service.expenses(person, staff=True, month=None)
            self.assertFalse(listing.can_edit)
            self.assertEqual(len(listing.items), len(self.repository.rows))
            with self.assertRaises(AuthenticationError):
                self.service.create(
                    person,
                    staff=True,
                    spent_on=date(2026, 12, 1),
                    cause="Fuel",
                    amount=Decimal("1"),
                    files=[],
                )
            self.level = "EDIT"
            self.assertTrue(self.service.expenses(person, staff=True, month=None).can_edit)
            self.service.create(
                person,
                staff=True,
                spent_on=date(2026, 12, 1),
                cause="Fuel",
                amount=Decimal("1"),
                files=[],
            )

    def test_wrong_roles_are_refused(self) -> None:
        self.level = "EDIT"
        for role, staff in (
            ("COMPANY_MANAGER", False),
            ("COMPANY_EMPLOYEE", False),
            ("CLIENT", False),
            ("CLIENT", True),
            ("COMPANY_ADMIN", True),
        ):
            with self.assertRaises(AuthenticationError) as caught:
                self.service.expenses(context(role), staff=staff, month=None)
            self.assertEqual(caught.exception.status_code, 403, (role, staff))

    def test_sniff_types(self) -> None:
        self.assertEqual(sniff_type(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "image/webp")
        self.assertEqual(sniff_type(b"\x00\x00\x00\x18ftypheic\x00\x00"), "image/heic")
        self.assertIsNone(sniff_type(b"<html>"))
        self.assertIsNone(sniff_type(b"GIF89a"))


class ExpenseAccessCatalogTests(unittest.TestCase):
    def test_expenses_are_off_for_everyone_and_never_for_clients(self) -> None:
        for role in ("MANAGER", "EMPLOYEE"):
            entry = access_catalog.find(role, "feature.expenses")
            assert entry is not None
            self.assertEqual(entry.default, "NONE")
            self.assertEqual([choice.value for choice in entry.choices], ["NONE", "VIEW", "EDIT"])
            self.assertIsNotNone(access_catalog.refusal(role, {}, "GET", "/workspace/expenses"))
            viewer = {"feature.expenses": "VIEW"}
            self.assertIsNone(access_catalog.refusal(role, viewer, "GET", "/workspace/expenses"))
            self.assertIsNotNone(
                access_catalog.refusal(role, viewer, "POST", "/workspace/expenses")
            )
            editor = {"feature.expenses": "EDIT"}
            self.assertIsNone(
                access_catalog.refusal(role, editor, "DELETE", "/workspace/expenses/x")
            )
        self.assertIsNone(access_catalog.find("CLIENT", "feature.expenses"))


if __name__ == "__main__":
    unittest.main()
