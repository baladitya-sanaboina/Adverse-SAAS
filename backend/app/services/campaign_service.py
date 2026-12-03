"""Campaigns (owner request 2026-12-03): a creator client's own brand deals.

The client moves each campaign along a board, like the Tasks board:
Lead -> Confirmed -> Pitched to Brand -> Brand Approved -> Recording -> Video Approval -> Posted
-> Payment Done, or Lost when the brand says no. Each campaign has an amount (+ GST when it
applies) and the payments that came in, so the page shows what was received and what is pending.
The client downloads an invoice in their own name (no Adverse branding) from their saved creator
details.

Private to the client: only the client's own login can reach these, the Admin has no API for them,
and the whole page is hidden for every client until the Admin turns it on in Access Control.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.database.connectivity import database_pool
from app.repositories.task_repository import TaskRepository
from app.schemas.authentication import AuthContext
from app.services.authentication_service import AuthenticationError

Stage = Literal[
    "LEAD",
    "CONFIRMED",
    "PITCHED",
    "BRAND_APPROVED",
    "RECORDING",
    "VIDEO_APPROVAL",
    "POSTED",
    "PAID",
    "LOST",
]
PaymentState = Literal["UNPAID", "PARTLY_PAID", "PAID"]
ZERO = Decimal("0")
CENT = Decimal("0.01")


def _link(value: str | None) -> str | None:
    text = (value or "").strip()
    if not text:
        return None
    if not text.lower().startswith(("http://", "https://")):
        raise ValueError("Links must start with http:// or https://")
    return text


def _text(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


# -- API shapes ------------------------------------------------------------------------------


class CampaignFields(BaseModel):
    code: str | None = Field(default=None, max_length=60)
    brand: str = Field(min_length=1, max_length=160)
    title: str | None = Field(default=None, max_length=200)
    platform: str = Field(default="Instagram", min_length=1, max_length=60)
    deliverables: str | None = Field(default=None, max_length=4000)
    agency_name: str | None = Field(default=None, max_length=200)
    agency_gstin: str | None = Field(default=None, max_length=20)
    agency_address: str | None = Field(default=None, max_length=1000)
    amount: Decimal = Field(default=ZERO, ge=0, le=Decimal("100000000"))
    gst_percent: Decimal | None = Field(default=None, ge=0, le=100)
    stage: Stage = "LEAD"
    posting_date: date | None = None
    invoice_date: date | None = None
    notes: str | None = Field(default=None, max_length=4000)
    brief_url: str | None = Field(default=None, max_length=1000)
    video_url: str | None = Field(default=None, max_length=1000)
    post_url: str | None = Field(default=None, max_length=1000)

    @field_validator("brief_url", "video_url", "post_url")
    @classmethod
    def _links(cls, value: str | None) -> str | None:
        return _link(value)

    @field_validator(
        "code", "title", "deliverables", "agency_name", "agency_gstin", "agency_address", "notes"
    )
    @classmethod
    def _texts(cls, value: str | None) -> str | None:
        return _text(value)

    @field_validator("brand", "platform")
    @classmethod
    def _required(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("This field is required")
        return text


class CampaignStageChange(BaseModel):
    stage: Stage


class CampaignPaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("100000000"))
    paid_on: date
    note: str | None = Field(default=None, max_length=200)


class CampaignPaymentOut(BaseModel):
    id: UUID
    amount: Decimal
    paid_on: date
    note: str | None = None


class CampaignOut(BaseModel):
    id: UUID
    code: str | None
    brand: str
    title: str | None
    platform: str
    deliverables: str | None
    agency_name: str | None
    agency_gstin: str | None
    agency_address: str | None
    amount: Decimal
    gst_percent: Decimal | None
    gst_amount: Decimal
    total: Decimal
    received: Decimal
    pending: Decimal
    payment_state: PaymentState
    stage: Stage
    posting_date: date | None
    invoice_date: date | None
    notes: str | None
    brief_url: str | None
    video_url: str | None
    post_url: str | None
    created_at: datetime
    stage_changed_at: datetime
    payments: list[CampaignPaymentOut]


class CreatorProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    title: str | None = Field(default=None, max_length=160)
    instagram: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    pan: str | None = Field(default=None, max_length=20)
    account_holder: str | None = Field(default=None, max_length=160)
    account_number: str | None = Field(default=None, max_length=40)
    ifsc: str | None = Field(default=None, max_length=20)
    bank_name: str | None = Field(default=None, max_length=120)

    @field_validator("*")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return _text(value)


class CreatorProfileOut(CreatorProfileIn):
    pass


class CampaignSummary(BaseModel):
    campaigns: int
    active: int
    value: Decimal
    received: Decimal
    pending: Decimal


class CampaignBoard(BaseModel):
    summary: CampaignSummary
    campaigns: list[CampaignOut]
    profile: CreatorProfileOut
    client_name: str


# -- storage ---------------------------------------------------------------------------------

_COLUMNS = (
    "id, code, brand, title, platform, deliverables, agency_name, agency_gstin, agency_address, "
    "amount, gst_percent, stage, posting_date, invoice_date, notes, brief_url, video_url, "
    "post_url, created_at, stage_changed_at"
)
_FIELDS = (
    "code",
    "brand",
    "title",
    "platform",
    "deliverables",
    "agency_name",
    "agency_gstin",
    "agency_address",
    "amount",
    "gst_percent",
    "stage",
    "posting_date",
    "invoice_date",
    "notes",
    "brief_url",
    "video_url",
    "post_url",
)
_PROFILE = (
    "name",
    "title",
    "instagram",
    "email",
    "phone",
    "pan",
    "account_holder",
    "account_number",
    "ifsc",
    "bank_name",
)


@dataclass(frozen=True)
class CampaignRow:
    id: UUID
    code: str | None
    brand: str
    title: str | None
    platform: str
    deliverables: str | None
    agency_name: str | None
    agency_gstin: str | None
    agency_address: str | None
    amount: Decimal
    gst_percent: Decimal | None
    stage: str
    posting_date: date | None
    invoice_date: date | None
    notes: str | None
    brief_url: str | None
    video_url: str | None
    post_url: str | None
    created_at: datetime
    stage_changed_at: datetime


@dataclass(frozen=True)
class PaymentRow:
    id: UUID
    campaign_id: UUID
    amount: Decimal
    paid_on: date
    note: str | None


class CampaignRepository:
    def for_client(self, company_id: UUID, client_id: UUID) -> list[CampaignRow]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_COLUMNS} FROM campaigns WHERE company_id=%s AND client_id=%s "
                "ORDER BY stage_changed_at DESC, created_at DESC",
                (company_id, client_id),
            )
            return [CampaignRow(*row) for row in cursor.fetchall()]

    def get(self, company_id: UUID, client_id: UUID, campaign_id: UUID) -> CampaignRow | None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_COLUMNS} FROM campaigns "
                "WHERE company_id=%s AND client_id=%s AND id=%s",
                (company_id, client_id, campaign_id),
            )
            row = cursor.fetchone()
            return CampaignRow(*row) if row else None

    def payments(self, campaign_ids: list[UUID]) -> list[PaymentRow]:
        if not campaign_ids:
            return []
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, campaign_id, amount, paid_on, note FROM campaign_payments "
                "WHERE campaign_id = ANY(%s) ORDER BY paid_on, created_at",
                (campaign_ids,),
            )
            return [PaymentRow(*row) for row in cursor.fetchall()]

    def create(
        self, company_id: UUID, client_id: UUID, by: UUID, values: dict[str, object]
    ) -> UUID:
        names = ", ".join(_FIELDS)
        marks = ", ".join(["%s"] * len(_FIELDS))
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO campaigns (company_id, client_id, created_by_id, {names}) "
                f"VALUES (%s, %s, %s, {marks}) RETURNING id",
                (company_id, client_id, by, *[values[name] for name in _FIELDS]),
            )
            row = cursor.fetchone()
            assert row is not None
            return UUID(str(row[0]))

    def update(self, campaign_id: UUID, values: dict[str, object], stage_moved: bool) -> None:
        names = [name for name in values if name in _FIELDS]
        sets = ", ".join(f"{name}=%s" for name in names)
        extra = ", stage_changed_at=NOW()" if stage_moved else ""
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE campaigns SET {sets}, updated_at=NOW(){extra} WHERE id=%s",
                (*[values[name] for name in names], campaign_id),
            )

    def delete(self, campaign_id: UUID) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM campaigns WHERE id=%s", (campaign_id,))

    def add_payment(self, campaign_id: UUID, payment: CampaignPaymentIn) -> None:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO campaign_payments (campaign_id, amount, paid_on, note) "
                "VALUES (%s, %s, %s, %s)",
                (campaign_id, payment.amount, payment.paid_on, _text(payment.note)),
            )

    def delete_payment(self, campaign_id: UUID, payment_id: UUID) -> bool:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM campaign_payments WHERE campaign_id=%s AND id=%s",
                (campaign_id, payment_id),
            )
            return bool(cursor.rowcount)

    def profile(self, client_id: UUID) -> dict[str, str | None]:
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {', '.join(_PROFILE)} FROM creator_profiles WHERE client_id=%s",
                (client_id,),
            )
            row = cursor.fetchone()
            return dict(zip(_PROFILE, row, strict=True)) if row else {}

    def save_profile(
        self, company_id: UUID, client_id: UUID, values: dict[str, str | None]
    ) -> None:
        names = ", ".join(_PROFILE)
        marks = ", ".join(["%s"] * len(_PROFILE))
        updates = ", ".join(f"{name}=EXCLUDED.{name}" for name in _PROFILE)
        with database_pool.connection(timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO creator_profiles (client_id, company_id, {names}) "
                f"VALUES (%s, %s, {marks}) ON CONFLICT (client_id) DO UPDATE SET {updates}, "
                "updated_at=NOW()",
                (client_id, company_id, *[values.get(name) for name in _PROFILE]),
            )


# -- service ---------------------------------------------------------------------------------


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT)


def totals(amount: Decimal, gst_percent: Decimal | None) -> tuple[Decimal, Decimal]:
    """(GST, total) for an amount."""
    gst = money(Decimal(amount) * Decimal(gst_percent or 0) / 100)
    return gst, money(Decimal(amount) + gst)


def payment_state(total: Decimal, received: Decimal) -> PaymentState:
    if received <= ZERO:
        return "UNPAID"
    return "PAID" if received >= total else "PARTLY_PAID"


class CampaignService:
    def __init__(
        self, repository: CampaignRepository | None = None, tasks: TaskRepository | None = None
    ) -> None:
        self.repository = repository or CampaignRepository()
        self.tasks = tasks or TaskRepository()

    def _client(self, context: AuthContext) -> tuple[UUID, UUID, str]:
        if context.role != "COMPANY_CLIENT" or context.company_id is None:
            raise AuthenticationError(
                403, "CLIENT_REQUIRED", "Campaigns belong to client accounts only."
            )
        client = self.tasks.get_client_for_user(context.company_id, context.user_id)
        if client is None:
            raise AuthenticationError(
                404, "CLIENT_PROFILE_NOT_FOUND", "No client profile is linked to this account."
            )
        return context.company_id, client.id, client.name

    def _campaign(self, company_id: UUID, client_id: UUID, campaign_id: UUID) -> CampaignRow:
        row = self.repository.get(company_id, client_id, campaign_id)
        if row is None:
            raise AuthenticationError(404, "CAMPAIGN_NOT_FOUND", "Campaign was not found.")
        return row

    @staticmethod
    def _out(row: CampaignRow, payments: list[PaymentRow]) -> CampaignOut:
        gst, total = totals(row.amount, row.gst_percent)
        received = money(sum((Decimal(item.amount) for item in payments), ZERO))
        return CampaignOut(
            id=row.id,
            code=row.code,
            brand=row.brand,
            title=row.title,
            platform=row.platform,
            deliverables=row.deliverables,
            agency_name=row.agency_name,
            agency_gstin=row.agency_gstin,
            agency_address=row.agency_address,
            amount=money(row.amount),
            gst_percent=row.gst_percent,
            gst_amount=gst,
            total=total,
            received=received,
            pending=max(ZERO, money(total - received)),
            payment_state=payment_state(total, received),
            stage=row.stage,
            posting_date=row.posting_date,
            invoice_date=row.invoice_date,
            notes=row.notes,
            brief_url=row.brief_url,
            video_url=row.video_url,
            post_url=row.post_url,
            created_at=row.created_at,
            stage_changed_at=row.stage_changed_at,
            payments=[
                CampaignPaymentOut(
                    id=item.id, amount=money(item.amount), paid_on=item.paid_on, note=item.note
                )
                for item in payments
            ],
        )

    def board(self, context: AuthContext) -> CampaignBoard:
        company_id, client_id, client_name = self._client(context)
        rows = self.repository.for_client(company_id, client_id)
        payments = self.repository.payments([row.id for row in rows])
        campaigns = [
            self._out(row, [item for item in payments if item.campaign_id == row.id])
            for row in rows
        ]
        # Value and pending count deals that are on (not leads, not lost).
        counted = [item for item in campaigns if item.stage not in ("LEAD", "LOST")]
        return CampaignBoard(
            summary=CampaignSummary(
                campaigns=len(campaigns),
                active=sum(1 for item in campaigns if item.stage not in ("PAID", "LOST")),
                value=money(sum((item.total for item in counted), ZERO)),
                received=money(sum((item.received for item in campaigns), ZERO)),
                pending=money(sum((item.pending for item in counted), ZERO)),
            ),
            campaigns=campaigns,
            profile=CreatorProfileOut(**self.repository.profile(client_id)),
            client_name=client_name,
        )

    def get(self, context: AuthContext, campaign_id: UUID) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        return self._out(row, self.repository.payments([row.id]))

    def create(self, context: AuthContext, request: CampaignFields) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        campaign_id = self.repository.create(
            company_id, client_id, context.user_id, request.model_dump()
        )
        return self.get(context, campaign_id)

    def update(
        self, context: AuthContext, campaign_id: UUID, request: CampaignFields
    ) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        self.repository.update(row.id, request.model_dump(), request.stage != row.stage)
        return self.get(context, campaign_id)

    def move(
        self, context: AuthContext, campaign_id: UUID, request: CampaignStageChange
    ) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        if request.stage != row.stage:
            self.repository.update(row.id, {"stage": request.stage}, True)
        return self.get(context, campaign_id)

    def delete(self, context: AuthContext, campaign_id: UUID) -> None:
        company_id, client_id, _ = self._client(context)
        self.repository.delete(self._campaign(company_id, client_id, campaign_id).id)

    def add_payment(
        self, context: AuthContext, campaign_id: UUID, request: CampaignPaymentIn
    ) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        self.repository.add_payment(row.id, request)
        return self.get(context, campaign_id)

    def delete_payment(
        self, context: AuthContext, campaign_id: UUID, payment_id: UUID
    ) -> CampaignOut:
        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        if not self.repository.delete_payment(row.id, payment_id):
            raise AuthenticationError(404, "PAYMENT_NOT_FOUND", "Payment was not found.")
        return self.get(context, campaign_id)

    def profile(self, context: AuthContext) -> CreatorProfileOut:
        _, client_id, _ = self._client(context)
        return CreatorProfileOut(**self.repository.profile(client_id))

    def save_profile(self, context: AuthContext, request: CreatorProfileIn) -> CreatorProfileOut:
        company_id, client_id, _ = self._client(context)
        self.repository.save_profile(company_id, client_id, request.model_dump())
        return CreatorProfileOut(**self.repository.profile(client_id))

    def invoice(self, context: AuthContext, campaign_id: UUID) -> tuple[bytes, str]:
        """The creator's own invoice for one campaign: (PDF bytes, file name)."""
        from app.services.campaign_invoice_pdf import render_campaign_invoice

        company_id, client_id, _ = self._client(context)
        row = self._campaign(company_id, client_id, campaign_id)
        campaign = self._out(row, self.repository.payments([row.id]))
        profile = CreatorProfileOut(**self.repository.profile(client_id))
        if not profile.name:
            raise AuthenticationError(
                422,
                "CREATOR_DETAILS_REQUIRED",
                "Add your invoice details (your name, PAN and bank) first, under Invoice details.",
            )
        pdf = render_campaign_invoice(campaign, profile, date.today())
        slug = "".join(ch if ch.isalnum() else "-" for ch in (campaign.code or campaign.brand))
        return pdf, f"Invoice-{slug.strip('-') or 'campaign'}.pdf"


campaign_service = CampaignService()
