"""Campaigns (owner request 2026-12-03): a creator client's own brand deals. Client only; the page
is switched on per client in Access Control and the Admin has no API for it."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response, status

from app.middleware.authentication import AuthenticatedContext
from app.schemas.registration import ErrorResponse
from app.services.campaign_service import (
    CampaignBoard,
    CampaignFields,
    CampaignOut,
    CampaignPaymentIn,
    CampaignStageChange,
    CreatorProfileIn,
    CreatorProfileOut,
    campaign_service,
)

router = APIRouter(prefix="/client-portal/campaigns", tags=["client-portal"])
ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not signed in."},
    403: {"model": ErrorResponse, "description": "Client accounts with Campaigns turned on only."},
    404: {"model": ErrorResponse, "description": "Campaign or payment not found."},
    422: {"model": ErrorResponse, "description": "Request validation failed."},
}


@router.get("", response_model=CampaignBoard, summary="My campaigns board", responses=ERRORS)
def board(context: AuthenticatedContext) -> CampaignBoard:
    return campaign_service.board(context)


@router.post(
    "", response_model=CampaignOut, status_code=201, summary="Add a campaign", responses=ERRORS
)
def create(request: CampaignFields, context: AuthenticatedContext) -> CampaignOut:
    return campaign_service.create(context, request)


@router.get(
    "/profile", response_model=CreatorProfileOut, summary="My invoice details", responses=ERRORS
)
def profile(context: AuthenticatedContext) -> CreatorProfileOut:
    return campaign_service.profile(context)


@router.put(
    "/profile",
    response_model=CreatorProfileOut,
    summary="Save my invoice details",
    responses=ERRORS,
)
def save_profile(request: CreatorProfileIn, context: AuthenticatedContext) -> CreatorProfileOut:
    return campaign_service.save_profile(context, request)


@router.get("/{campaign_id}", response_model=CampaignOut, summary="One campaign", responses=ERRORS)
def get(campaign_id: UUID, context: AuthenticatedContext) -> CampaignOut:
    return campaign_service.get(context, campaign_id)


@router.put(
    "/{campaign_id}", response_model=CampaignOut, summary="Change a campaign", responses=ERRORS
)
def update(
    campaign_id: UUID, request: CampaignFields, context: AuthenticatedContext
) -> CampaignOut:
    return campaign_service.update(context, campaign_id, request)


@router.post(
    "/{campaign_id}/stage",
    response_model=CampaignOut,
    summary="Move a campaign on the board",
    responses=ERRORS,
)
def move(
    campaign_id: UUID, request: CampaignStageChange, context: AuthenticatedContext
) -> CampaignOut:
    return campaign_service.move(context, campaign_id, request)


@router.delete(
    "/{campaign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a campaign",
    responses=ERRORS,
)
def delete(campaign_id: UUID, context: AuthenticatedContext) -> None:
    campaign_service.delete(context, campaign_id)


@router.post(
    "/{campaign_id}/payments",
    response_model=CampaignOut,
    summary="Record a payment that came in",
    responses=ERRORS,
)
def add_payment(
    campaign_id: UUID, request: CampaignPaymentIn, context: AuthenticatedContext
) -> CampaignOut:
    return campaign_service.add_payment(context, campaign_id, request)


@router.delete(
    "/{campaign_id}/payments/{payment_id}",
    response_model=CampaignOut,
    summary="Remove a payment",
    responses=ERRORS,
)
def delete_payment(
    campaign_id: UUID, payment_id: UUID, context: AuthenticatedContext
) -> CampaignOut:
    return campaign_service.delete_payment(context, campaign_id, payment_id)


@router.get("/{campaign_id}/invoice.pdf", summary="My invoice for this campaign", responses=ERRORS)
def invoice(campaign_id: UUID, context: AuthenticatedContext) -> Response:
    pdf, name = campaign_service.invoice(context, campaign_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
