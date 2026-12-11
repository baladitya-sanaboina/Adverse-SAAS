"""Expenses (owner request 2026-12-11): the Admin's own spending notebook with bill images.

Not part of payments or earnings. The Admin uses /company/expenses; a manager or employee
uses /workspace/expenses only when the Admin gives them Expenses in Access Control.
"""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.middleware.authentication import AuthenticatedContext
from app.schemas.expenses import ExpenseItem, ExpenseListResponse, ExpenseUpdate
from app.schemas.registration import ErrorResponse
from app.services.expense_service import expense_service

ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "Expenses are not open to this account."},
    404: {"model": ErrorResponse, "description": "The expense or image was not found."},
    413: {"model": ErrorResponse, "description": "An image is larger than 10 MB."},
    415: {"model": ErrorResponse, "description": "The file is not a photo or PDF."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}

admin_router = APIRouter(prefix="/company/expenses", tags=["expenses"])
staff_router = APIRouter(prefix="/workspace/expenses", tags=["expenses"])


def _routes(router: APIRouter, staff: bool) -> None:
    @router.get("", response_model=ExpenseListResponse, summary="Expenses", responses=ERRORS)
    def list_expenses(
        context: AuthenticatedContext,
        response: Response,
        month: str | None = Query(default=None, pattern=r"^(\d{4}-\d{2}|all)$"),
        search: str = Query(default="", max_length=100),
    ) -> ExpenseListResponse:
        response.headers["Cache-Control"] = "no-store"
        return expense_service.expenses(context, staff=staff, month=month, search=search)

    @router.post(
        "", response_model=ExpenseItem, status_code=201, summary="Add an expense", responses=ERRORS
    )
    def create_expense(
        context: AuthenticatedContext,
        spent_on: date = Form(...),
        cause: str = Form(..., max_length=2000),
        amount: Decimal = Form(...),
        files: list[UploadFile] = File(default=[]),
    ) -> ExpenseItem:
        return expense_service.create(
            context, staff=staff, spent_on=spent_on, cause=cause, amount=amount, files=files
        )

    @router.patch(
        "/{expense_id}", response_model=ExpenseItem, summary="Edit an expense", responses=ERRORS
    )
    def update_expense(
        expense_id: UUID, request: ExpenseUpdate, context: AuthenticatedContext
    ) -> ExpenseItem:
        return expense_service.update(context, staff=staff, expense_id=expense_id, request=request)

    @router.delete("/{expense_id}", status_code=204, summary="Delete an expense", responses=ERRORS)
    def delete_expense(expense_id: UUID, context: AuthenticatedContext) -> None:
        expense_service.delete(context, staff=staff, expense_id=expense_id)

    @router.post(
        "/{expense_id}/images",
        response_model=ExpenseItem,
        status_code=201,
        summary="Add bill images (at most 5 per expense, 10 MB each)",
        responses=ERRORS,
    )
    def add_images(
        expense_id: UUID, context: AuthenticatedContext, files: list[UploadFile] = File(...)
    ) -> ExpenseItem:
        return expense_service.add_images(context, staff=staff, expense_id=expense_id, files=files)

    @router.delete(
        "/{expense_id}/images/{image_id}",
        response_model=ExpenseItem,
        summary="Remove a bill image",
        responses=ERRORS,
    )
    def delete_image(
        expense_id: UUID, image_id: UUID, context: AuthenticatedContext
    ) -> ExpenseItem:
        return expense_service.delete_image(
            context, staff=staff, expense_id=expense_id, image_id=image_id
        )

    @router.get("/{expense_id}/images/{image_id}", summary="Open a bill image", responses=ERRORS)
    def open_image(expense_id: UUID, image_id: UUID, context: AuthenticatedContext) -> FileResponse:
        path, name, mime = expense_service.image_file(
            context, staff=staff, expense_id=expense_id, image_id=image_id
        )
        return FileResponse(
            path,
            media_type=mime,
            filename=name,
            content_disposition_type="inline",
            headers={
                "Cache-Control": "private, no-store",
                # Only sniffed photos and PDFs are ever stored, so nothing here can run script.
                "X-Content-Type-Options": "nosniff",
            },
        )


_routes(admin_router, staff=False)
_routes(staff_router, staff=True)
