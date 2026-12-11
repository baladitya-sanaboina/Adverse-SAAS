"""Expenses (owner request 2026-12-11): the Admin's own spending notebook. Not part of
payments, earnings, budgets or invoices."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ExpenseImage(BaseModel):
    id: UUID
    file_name: str
    mime_type: str
    size_bytes: int
    is_image: bool
    created_at: datetime


class ExpenseItem(BaseModel):
    id: UUID
    spent_on: date
    cause: str
    amount: Decimal
    currency: str
    added_by: str
    created_at: datetime
    updated_at: datetime
    images: list[ExpenseImage] = []


class ExpenseSummary(BaseModel):
    month: str  # YYYY-MM the totals are for
    month_total: Decimal
    month_count: int
    year_total: Decimal
    all_total: Decimal
    currency: str


class ExpenseListResponse(BaseModel):
    items: list[ExpenseItem]
    # Total of the items shown (the month or the search).
    shown_total: Decimal
    summary: ExpenseSummary
    can_edit: bool
    max_images: int


class ExpenseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spent_on: date
    cause: str = Field(min_length=1, max_length=300)
    amount: Decimal = Field(gt=0, le=Decimal("9999999999.99"), decimal_places=2)

    @field_validator("cause")
    @classmethod
    def strip_cause(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Write what the money was spent on.")
        return value
