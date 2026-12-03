"""Campaigns (owner request 2026-12-03)."""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from app.schemas.authentication import AuthContext
from app.services import access_catalog
from app.services.authentication_service import AuthenticationError
from app.services.campaign_invoice_pdf import indian, render_campaign_invoice
from app.services.campaign_service import (
    CampaignFields,
    CampaignPaymentIn,
    CampaignRow,
    CampaignService,
    CampaignStageChange,
    CreatorProfileOut,
    PaymentRow,
    payment_state,
    totals,
)

COMPANY = uuid4()
CLIENT = uuid4()


def context(role: str = "COMPANY_CLIENT") -> AuthContext:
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


class FakeTasks:
    def get_client_for_user(self, company_id: UUID, user_id: UUID) -> Any:
        return SimpleNamespace(id=CLIENT, name="Path of Aditya", code="CLT-1")


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[UUID, CampaignRow] = {}
        self.paid: list[PaymentRow] = []
        self.saved_profile: dict[str, str | None] = {}

    def for_client(self, company_id: UUID, client_id: UUID) -> list[CampaignRow]:
        return list(self.rows.values())

    def get(self, company_id: UUID, client_id: UUID, campaign_id: UUID) -> CampaignRow | None:
        return self.rows.get(campaign_id) if client_id == CLIENT else None

    def payments(self, ids: list[UUID]) -> list[PaymentRow]:
        return [item for item in self.paid if item.campaign_id in ids]

    def create(self, company_id: UUID, client_id: UUID, by: UUID, values: dict[str, Any]) -> UUID:
        new = uuid4()
        now = datetime.now(UTC)
        self.rows[new] = CampaignRow(id=new, created_at=now, stage_changed_at=now, **values)
        return new

    def update(self, campaign_id: UUID, values: dict[str, Any], moved: bool) -> None:
        from dataclasses import replace

        self.rows[campaign_id] = replace(self.rows[campaign_id], **values)

    def delete(self, campaign_id: UUID) -> None:
        self.rows.pop(campaign_id)

    def add_payment(self, campaign_id: UUID, payment: CampaignPaymentIn) -> None:
        self.paid.append(PaymentRow(uuid4(), campaign_id, payment.amount, payment.paid_on, None))

    def delete_payment(self, campaign_id: UUID, payment_id: UUID) -> bool:
        before = len(self.paid)
        self.paid = [item for item in self.paid if item.id != payment_id]
        return len(self.paid) < before

    def profile(self, client_id: UUID) -> dict[str, str | None]:
        return dict(self.saved_profile)

    def save_profile(self, company_id: UUID, client_id: UUID, values: dict[str, Any]) -> None:
        self.saved_profile = values


class MoneyTests(unittest.TestCase):
    def test_totals_and_payment_state(self) -> None:
        self.assertEqual(totals(Decimal("85000"), None), (Decimal("0.00"), Decimal("85000.00")))
        self.assertEqual(
            totals(Decimal("85000"), Decimal("18")), (Decimal("15300.00"), Decimal("100300.00"))
        )
        self.assertEqual(payment_state(Decimal("100"), Decimal("0")), "UNPAID")
        self.assertEqual(payment_state(Decimal("100"), Decimal("40")), "PARTLY_PAID")
        self.assertEqual(payment_state(Decimal("100"), Decimal("100")), "PAID")

    def test_indian_grouping(self) -> None:
        self.assertEqual(indian(Decimal("85000")), "85,000")
        self.assertEqual(indian(Decimal("125000.5")), "1,25,000.50")
        self.assertEqual(indian(Decimal("999")), "999")
        self.assertEqual(indian(Decimal("12345678")), "1,23,45,678")


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepository()
        self.service = CampaignService(self.repo, FakeTasks())  # type: ignore[arg-type]

    def test_only_clients_have_campaigns(self) -> None:
        for role in ("COMPANY_ADMIN", "COMPANY_MANAGER", "COMPANY_EMPLOYEE"):
            with self.assertRaises(AuthenticationError) as error:
                self.service.board(context(role))
            self.assertEqual(error.exception.status_code, 403)

    def test_board_counts_received_and_pending(self) -> None:
        me = context()
        deal = self.service.create(
            me, CampaignFields(brand="ICICI", amount=Decimal("85000"), stage="CONFIRMED")
        )
        self.service.create(me, CampaignFields(brand="Lead only", amount=Decimal("5000")))
        self.service.add_payment(
            me, deal.id, CampaignPaymentIn(amount=Decimal("35000"), paid_on=date(2026, 12, 1))
        )
        board = self.service.board(me)
        self.assertEqual(board.summary.campaigns, 2)
        self.assertEqual(board.summary.value, Decimal("85000.00"))  # leads are not counted
        self.assertEqual(board.summary.received, Decimal("35000.00"))
        self.assertEqual(board.summary.pending, Decimal("50000.00"))
        moved = self.service.move(me, deal.id, CampaignStageChange(stage="POSTED"))
        self.assertEqual(moved.stage, "POSTED")
        self.assertEqual(moved.payment_state, "PARTLY_PAID")

    def test_links_must_be_web_links(self) -> None:
        with self.assertRaises(ValueError):
            CampaignFields(brand="X", video_url="drive/abc")

    def test_invoice_needs_creator_details_and_never_says_adverse(self) -> None:
        me = context()
        deal = self.service.create(
            me,
            CampaignFields(
                brand="ICICI",
                code="BRAND_2026_01",
                amount=Decimal("85000"),
                agency_name="Example Media Pvt Ltd",
                deliverables="One reel",
            ),
        )
        with self.assertRaises(AuthenticationError):
            self.service.invoice(me, deal.id)
        self.repo.saved_profile = {"name": "Test Creator", "pan": "ABCDE1234F"}
        pdf, name = self.service.invoice(me, deal.id)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(name, "Invoice-BRAND-2026-01.pdf")
        self.assertNotIn(b"Adverse", pdf)

    def test_render_does_not_need_bank_details(self) -> None:
        campaign = self.service.create(context(), CampaignFields(brand="Brand"))
        pdf = render_campaign_invoice(
            campaign, CreatorProfileOut(name="Creator"), date(2026, 12, 3)
        )
        self.assertTrue(pdf.startswith(b"%PDF"))


class AccessTests(unittest.TestCase):
    def test_campaigns_hidden_for_clients_until_turned_on(self) -> None:
        values = access_catalog.defaults("CLIENT")
        self.assertEqual(values["page.campaigns"], "OFF")
        self.assertIsNotNone(
            access_catalog.refusal("CLIENT", values, "GET", "/client-portal/campaigns")
        )
        values["page.campaigns"] = "ON"
        self.assertIsNone(
            access_catalog.refusal("CLIENT", values, "GET", "/client-portal/campaigns")
        )


if __name__ == "__main__":
    unittest.main()
