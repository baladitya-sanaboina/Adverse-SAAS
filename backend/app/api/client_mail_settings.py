"""Client notification emails on or off (owner request 2026-12-03). Admin only."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.database.connectivity import database_pool
from app.middleware.authentication import AuthenticatedContext
from app.schemas.authentication import AuthContext
from app.schemas.registration import ErrorResponse
from app.services.authentication_service import AuthenticationError

router = APIRouter(prefix="/company/client-mail-settings", tags=["company-settings"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "Only the Company Admin can do this."},
    404: {"model": ErrorResponse, "description": "The client was not found."},
}


class ClientMailSetting(BaseModel):
    id: UUID
    name: str
    code: str
    email: str | None
    emails_on: bool


class ClientMailSettings(BaseModel):
    items: list[ClientMailSetting]


class ClientMailChange(BaseModel):
    client_id: UUID
    emails_on: bool


def _admin(context: AuthContext) -> UUID:
    if context.role != "COMPANY_ADMIN" or context.company_id is None:
        raise AuthenticationError(
            403, "COMPANY_ADMIN_REQUIRED", "Only the Company Admin can do this."
        )
    return context.company_id


def _list(company_id: UUID) -> ClientMailSettings:
    with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT id, name, code, NULLIF(email, ''), email_notifications FROM clients "
            "WHERE company_id=%s AND status='ACTIVE' ORDER BY name",
            (company_id,),
        )
        return ClientMailSettings(
            items=[
                ClientMailSetting(id=r[0], name=r[1], code=r[2], email=r[3], emails_on=r[4])
                for r in cursor.fetchall()
            ]
        )


@router.get(
    "", response_model=ClientMailSettings, summary="Clients and their emails", responses=ERRORS
)
def settings_list(context: AuthenticatedContext) -> ClientMailSettings:
    return _list(_admin(context))


@router.put(
    "",
    response_model=ClientMailSettings,
    summary="Turn a client's emails on or off",
    responses=ERRORS,
)
def settings_change(request: ClientMailChange, context: AuthenticatedContext) -> ClientMailSettings:
    company_id = _admin(context)
    with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE clients SET email_notifications=%s, updated_at=NOW() "
            "WHERE company_id=%s AND id=%s",
            (request.emails_on, company_id, request.client_id),
        )
        if cursor.rowcount == 0:
            raise AuthenticationError(404, "CLIENT_NOT_FOUND", "Client was not found.")
    return _list(company_id)
