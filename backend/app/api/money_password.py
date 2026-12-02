"""The Admin dashboard's "Show amounts" password (owner request 2026-12-02).

It used to be fixed in the app (3422). Now it is kept on the server as a hash: the dashboard asks
the server whether a typed password is right, and Company settings can change it once the Admin
confirms with their own login password. Until it is changed the old 3422 still works.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.database.connectivity import database_pool
from app.middleware.authentication import AuthenticatedContext
from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError
from app.services.password_service import hash_password, verify_password

DEFAULT_PASSWORD = "3422"

router = APIRouter(prefix="/company/money-password", tags=["company-settings"])


class MoneyPasswordCheck(BaseModel):
    password: str = Field(min_length=1, max_length=64)


class MoneyPasswordCheckResponse(BaseModel):
    ok: bool


class MoneyPasswordChange(BaseModel):
    admin_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=4, max_length=32)


def _admin(context: AuthContext) -> None:
    if context.role != "COMPANY_ADMIN" or context.company_id is None:
        raise AuthenticationError(
            403, "COMPANY_ADMIN_REQUIRED", "Only the Company Admin can do this."
        )


@router.post("/check", response_model=MoneyPasswordCheckResponse)
def check(request: MoneyPasswordCheck, context: AuthenticatedContext) -> MoneyPasswordCheckResponse:
    _admin(context)
    with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT money_password_hash FROM companies WHERE id=%s", (context.company_id,)
        )
        row = cursor.fetchone()
    stored = row[0] if row else None
    if not stored:
        return MoneyPasswordCheckResponse(ok=request.password == DEFAULT_PASSWORD)
    return MoneyPasswordCheckResponse(ok=verify_password(request.password, str(stored)))


@router.put("", status_code=status.HTTP_204_NO_CONTENT)
def change(request: MoneyPasswordChange, context: AuthenticatedContext) -> None:
    _admin(context)
    with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT password_hash FROM users WHERE id=%s", (context.user_id,))
        row = cursor.fetchone()
        if row is None or not row[0] or not verify_password(request.admin_password, str(row[0])):
            raise AuthenticationError(
                403, "ADMIN_PASSWORD_WRONG", "Your login password is not right."
            )
        cursor.execute(
            "UPDATE companies SET money_password_hash=%s, updated_at=NOW() WHERE id=%s",
            (hash_password(request.new_password.strip()), context.company_id),
        )
