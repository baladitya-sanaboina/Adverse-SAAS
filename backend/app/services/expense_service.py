"""Expenses (owner request 2026-12-11): the Admin's own spending notebook with bill images.

Strictly apart from payments, earnings, budgets, invoices and reports: nothing here reads
finance data and nothing in finance reads expenses. Managers and employees get the page only
when the Admin gives it to them in Access Control (default No access).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import UploadFile
from pydantic import ValidationError

from app.repositories.expense_repository import ExpenseImageRow, ExpenseRepository, ExpenseRow
from app.schemas.authentication import AuthContext
from app.schemas.expenses import (
    ExpenseImage,
    ExpenseItem,
    ExpenseListResponse,
    ExpenseSummary,
    ExpenseUpdate,
)
from app.services.authentication_service import AuthenticationError
from app.services.task_file_storage import StoredFile, TaskFileStorage

ACCESS_KEY = "feature.expenses"
STAFF_ROLES = ("COMPANY_MANAGER", "COMPANY_EMPLOYEE")
MAX_IMAGES = 5
MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/heic")
_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}


def sniff_type(head: bytes) -> str | None:
    """The real type of a bill from its first bytes; None for anything else."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return "image/heic"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _month_range(month: str) -> tuple[date, date]:
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError as error:
        raise AuthenticationError(422, "BAD_MONTH", "Pick a month like 2026-12.") from error
    end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end


def _fields(spent_on: date, cause: str, amount: Decimal) -> ExpenseUpdate:
    try:
        return ExpenseUpdate(spent_on=spent_on, cause=cause, amount=amount)
    except ValidationError as error:
        first = error.errors()[0]
        field = str(first["loc"][0]) if first.get("loc") else "expense"
        messages = {
            "cause": "Write what the money was spent on (up to 300 characters).",
            "amount": "Enter an amount above 0 with at most 2 decimals.",
            "spent_on": "Pick the date of the expense.",
        }
        raise AuthenticationError(
            422, "BAD_EXPENSE", messages.get(field, "Check the expense.")
        ) from error


class ExpenseService:
    def __init__(
        self,
        repository: ExpenseRepository | None = None,
        storage: TaskFileStorage | None = None,
        access: Callable[[AuthContext], str] | None = None,
        today: Callable[[str], date] | None = None,
    ):
        self.repository = repository or ExpenseRepository()
        self.storage = storage or TaskFileStorage(
            Path("private-storage/expense-images"), MAX_IMAGE_BYTES
        )
        # The person's Expenses level; tests pass their own.
        self.access = access
        self.today = today or (lambda zone: datetime.now(ZoneInfo(zone)).date())

    # Who may do what ---------------------------------------------------------------------

    def _level(self, context: AuthContext) -> str:
        if self.access is not None:
            return self.access(context)
        from app.services.access_control_service import access_control_service

        return access_control_service.values(context).get(ACCESS_KEY, "NONE")

    def _company(self, context: AuthContext, *, staff: bool, write: bool) -> tuple[UUID, bool]:
        """The company and whether this person can add and edit."""
        if context.company_id is None:
            raise _refused()
        if not staff:
            if context.role != "COMPANY_ADMIN":
                raise _refused()
            return context.company_id, True
        if context.role not in STAFF_ROLES:
            raise _refused()
        level = self._level(context)
        if level not in ("VIEW", "EDIT"):
            raise _refused()
        if write and level != "EDIT":
            raise AuthenticationError(
                403, "EXPENSES_EDIT_REQUIRED", "Your Expenses access is view only."
            )
        return context.company_id, level == "EDIT"

    # Reading ------------------------------------------------------------------------------

    def expenses(
        self, context: AuthContext, *, staff: bool, month: str | None, search: str = ""
    ) -> ExpenseListResponse:
        company_id, can_edit = self._company(context, staff=staff, write=False)
        currency, zone = self.repository.settings(company_id)
        try:
            today = self.today(zone)
        except Exception:
            today = self.today("UTC")
        search = " ".join(search.split())[:100]
        every_month = month == "all"
        chosen = today.strftime("%Y-%m") if every_month or not month else month
        start, end = _month_range(chosen)
        rows = self.repository.find(
            company_id, None if every_month else start, None if every_month else end, search
        )
        totals = self.repository.totals(company_id, start, end, start.year)
        images = self._images(company_id, [row.id for row in rows])
        items = [self._item(row, images.get(row.id, [])) for row in rows]
        return ExpenseListResponse(
            items=items,
            shown_total=sum((row.amount for row in rows), Decimal("0")),
            summary=ExpenseSummary(
                month=chosen,
                month_total=totals.month_total,
                month_count=totals.month_count,
                year_total=totals.year_total,
                all_total=totals.all_total,
                currency=currency,
            ),
            can_edit=can_edit,
            max_images=MAX_IMAGES,
        )

    def image_file(
        self, context: AuthContext, *, staff: bool, expense_id: UUID, image_id: UUID
    ) -> tuple[Path, str, str]:
        company_id, _ = self._company(context, staff=staff, write=False)
        image = next(
            (row for row in self.repository.images(company_id, [expense_id]) if row.id == image_id),
            None,
        )
        if image is None:
            raise _not_found()
        return self.storage.path_for(image.storage_path), image.file_name, image.mime_type

    # Writing ------------------------------------------------------------------------------

    def create(
        self,
        context: AuthContext,
        *,
        staff: bool,
        spent_on: date,
        cause: str,
        amount: Decimal,
        files: list[UploadFile],
    ) -> ExpenseItem:
        company_id, _ = self._company(context, staff=staff, write=True)
        fields = _fields(spent_on, cause, amount)
        uploads = [upload for upload in files if upload.filename]
        if len(uploads) > MAX_IMAGES:
            raise _too_many()
        stored = self._store(company_id, context.user_id, uploads)
        try:
            currency, _ = self.repository.settings(company_id)
            expense_id = self.repository.create(
                company_id, context.user_id, fields.spent_on, fields.cause, fields.amount, currency
            )
            for item in stored:
                self.repository.add_image(
                    company_id,
                    expense_id,
                    context.user_id,
                    item.file_name,
                    item.storage_path,
                    item.mime_type,
                    item.size_bytes,
                    MAX_IMAGES,
                )
        except BaseException:
            for item in stored:
                self.storage.delete(item.storage_path)
            raise
        return self._load(company_id, expense_id)

    def update(
        self, context: AuthContext, *, staff: bool, expense_id: UUID, request: ExpenseUpdate
    ) -> ExpenseItem:
        company_id, _ = self._company(context, staff=staff, write=True)
        if not self.repository.update(
            company_id, expense_id, request.spent_on, request.cause, request.amount
        ):
            raise _not_found()
        return self._load(company_id, expense_id)

    def add_images(
        self, context: AuthContext, *, staff: bool, expense_id: UUID, files: list[UploadFile]
    ) -> ExpenseItem:
        company_id, _ = self._company(context, staff=staff, write=True)
        uploads = [upload for upload in files if upload.filename]
        if not uploads:
            raise AuthenticationError(422, "NO_FILES", "Choose at least one image.")
        if self.repository.get(company_id, expense_id) is None:
            raise _not_found()
        existing = len(self.repository.images(company_id, [expense_id]))
        if existing + len(uploads) > MAX_IMAGES:
            raise _too_many()
        stored = self._store(company_id, context.user_id, uploads)
        for index, item in enumerate(stored):
            added = self.repository.add_image(
                company_id,
                expense_id,
                context.user_id,
                item.file_name,
                item.storage_path,
                item.mime_type,
                item.size_bytes,
                MAX_IMAGES,
            )
            if not added:
                for left in stored[index:]:
                    self.storage.delete(left.storage_path)
                raise _too_many()
        return self._load(company_id, expense_id)

    def delete_image(
        self, context: AuthContext, *, staff: bool, expense_id: UUID, image_id: UUID
    ) -> ExpenseItem:
        company_id, _ = self._company(context, staff=staff, write=True)
        removed = self.repository.delete_image(company_id, expense_id, image_id)
        if removed is None:
            raise _not_found()
        self.storage.delete(removed.storage_path)
        return self._load(company_id, expense_id)

    def delete(self, context: AuthContext, *, staff: bool, expense_id: UUID) -> None:
        company_id, _ = self._company(context, staff=staff, write=True)
        paths = self.repository.delete(company_id, expense_id)
        if paths is None:
            raise _not_found()
        for path in paths:
            self.storage.delete(path)

    # Helpers ------------------------------------------------------------------------------

    def _store(
        self, company_id: UUID, actor_id: UUID, uploads: list[UploadFile]
    ) -> list[StoredFile]:
        """Saves each upload and keeps it only when its bytes really are an image or a PDF."""
        stored: list[StoredFile] = []
        try:
            for upload in uploads:
                saved = self.storage.save(company_id, actor_id, upload)
                stored.append(saved)
                with self.storage.path_for(saved.storage_path).open("rb") as handle:
                    real_type = sniff_type(handle.read(16))
                if real_type is None:
                    raise AuthenticationError(
                        415,
                        "UNSUPPORTED_FILE",
                        f"{saved.file_name} is not a photo or PDF. "
                        "Use JPG, PNG, WEBP, HEIC or PDF.",
                    )
                stored[-1] = StoredFile(
                    saved.storage_path, saved.file_name, real_type, saved.size_bytes
                )
        except BaseException:
            for item in stored:
                self.storage.delete(item.storage_path)
            raise
        return stored

    def _images(self, company_id: UUID, ids: list[UUID]) -> dict[UUID, list[ExpenseImageRow]]:
        grouped: dict[UUID, list[ExpenseImageRow]] = {}
        for image in self.repository.images(company_id, ids):
            grouped.setdefault(image.expense_id, []).append(image)
        return grouped

    def _load(self, company_id: UUID, expense_id: UUID) -> ExpenseItem:
        row = self.repository.get(company_id, expense_id)
        if row is None:
            raise _not_found()
        return self._item(row, self._images(company_id, [expense_id]).get(expense_id, []))

    @staticmethod
    def _item(row: ExpenseRow, images: list[ExpenseImageRow]) -> ExpenseItem:
        return ExpenseItem(
            id=row.id,
            spent_on=row.spent_on,
            cause=row.cause,
            amount=row.amount,
            currency=row.currency,
            added_by=row.created_by_name,
            created_at=row.created_at,
            updated_at=row.updated_at,
            images=[
                ExpenseImage(
                    id=image.id,
                    file_name=image.file_name,
                    mime_type=image.mime_type,
                    size_bytes=image.size_bytes,
                    is_image=image.mime_type in IMAGE_TYPES,
                    created_at=image.created_at,
                )
                for image in images
            ],
        )


def _refused() -> AuthenticationError:
    return AuthenticationError(403, "EXPENSES_ACCESS_REQUIRED", "Expenses are for the Admin only.")


def _not_found() -> AuthenticationError:
    return AuthenticationError(404, "EXPENSE_NOT_FOUND", "That expense was not found.")


def _too_many() -> AuthenticationError:
    return AuthenticationError(
        422, "TOO_MANY_IMAGES", f"An expense can have at most {MAX_IMAGES} images."
    )


expense_service = ExpenseService()
