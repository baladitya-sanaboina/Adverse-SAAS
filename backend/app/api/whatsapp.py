"""Meta's WhatsApp webhook (owner request 2026-12-08).

GET: Meta checks the callback URL once, with the verify token typed into the App Dashboard.
POST: delivery statuses and messages people send us, signed with the app secret.
No login: Meta calls these, so they live outside the tenant check (see main.py).
"""

from __future__ import annotations

import hmac
import json
import logging

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from starlette.responses import PlainTextResponse, Response

from app.core.settings import settings
from app.services.whatsapp_service import verify_signature, whatsapp_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp-webhook"])


@router.get("", summary="Meta webhook verification", include_in_schema=False)
def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
) -> Response:
    expected = settings.whatsapp_verify_token.get_secret_value()
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    return PlainTextResponse("Forbidden", status_code=403)


@router.post("", summary="Meta webhook events", include_in_schema=False)
async def receive(request: Request) -> Response:
    raw = await request.body()
    if not verify_signature(raw, request.headers.get("x-hub-signature-256")):
        return PlainTextResponse("Invalid signature", status_code=403)
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return PlainTextResponse("Bad JSON", status_code=400)
    # Meta retries anything that is not a quick 200, so errors are logged, never returned.
    await run_in_threadpool(whatsapp_service.handle_webhook, payload)
    return PlainTextResponse("OK")
