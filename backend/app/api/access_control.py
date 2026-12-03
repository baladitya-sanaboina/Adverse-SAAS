"""Access Control (owner request 2026-12-03): page and feature switches for managers, employees
and clients, per role and per person. Admin only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.middleware.authentication import AuthenticatedContext
from app.schemas.registration import ErrorResponse
from app.services.access_control_service import (
    AccessChange,
    AccessOverview,
    AccessReset,
    access_control_service,
)

router = APIRouter(prefix="/company/access-control", tags=["access-control"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Authentication is required."},
    403: {"model": ErrorResponse, "description": "Only the Company Admin manages access."},
    404: {"model": ErrorResponse, "description": "The switch or person was not found."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}


@router.get(
    "",
    response_model=AccessOverview,
    summary="Every switch, role default and person",
    responses=ERRORS,
)
def overview(context: AuthenticatedContext) -> AccessOverview:
    return access_control_service.overview(context)


@router.put(
    "",
    response_model=AccessOverview,
    summary="Set one switch for a role or a person",
    responses=ERRORS,
)
def change(request: AccessChange, context: AuthenticatedContext) -> AccessOverview:
    return access_control_service.change(context, request)


@router.post(
    "/reset",
    response_model=AccessOverview,
    summary="Put a person back on the role default",
    responses=ERRORS,
)
def reset(request: AccessReset, context: AuthenticatedContext) -> AccessOverview:
    return access_control_service.reset(context, request)
