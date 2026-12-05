"""Money-first dashboards (owner request 2026-12-05): aging of unpaid work, change against the
previous period, and who may see what."""

import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from app.repositories.dashboard_insights_repository import BilledItemRow, PersonDeliveryRow
from app.services.authentication_service import AuthenticationError
from app.services.dashboard_insights_service import (
    DashboardInsightsService,
    age_unpaid,
    change_pct,
    performance,
)
from app.services.finance_service import FinanceService

TODAY = date(2026, 12, 5)


class AgingTest(unittest.TestCase):
    def test_money_due_belongs_to_the_newest_work(self) -> None:
        client = uuid4()
        items = [  # newest first, as the query returns them
            BilledItemRow(client, date(2026, 12, 1), Decimal("1000")),
            BilledItemRow(client, date(2026, 10, 20), Decimal("1000")),
            BilledItemRow(client, date(2026, 9, 1), Decimal("1000")),
        ]
        buckets, oldest = age_unpaid({client: Decimal("1500")}, items, TODAY)
        self.assertEqual(buckets.days_0_30, Decimal("1000.00"))
        self.assertEqual(buckets.days_31_60, Decimal("500.00"))
        self.assertEqual(buckets.days_60_plus, Decimal("0.00"))
        self.assertEqual(oldest[client], 46)

    def test_paid_up_clients_are_not_aged(self) -> None:
        client = uuid4()
        items = [BilledItemRow(client, date(2026, 1, 1), Decimal("900"))]
        buckets, oldest = age_unpaid({client: Decimal("0")}, items, TODAY)
        self.assertEqual(buckets.days_60_plus, Decimal("0.00"))
        self.assertEqual(oldest, {})


class ChangeTest(unittest.TestCase):
    def test_change_against_previous(self) -> None:
        self.assertEqual(change_pct(Decimal("150"), Decimal("100")), 50.0)
        self.assertEqual(change_pct(Decimal("50"), Decimal("-100")), 150.0)
        self.assertIsNone(change_pct(Decimal("50"), Decimal("0")))
        self.assertIsNone(change_pct(Decimal("50"), None))

    def test_on_time_percent(self) -> None:
        row = PersonDeliveryRow(uuid4(), delivered=5, with_due=4, on_time=3, turnaround_days=2.5)
        numbers = performance(row, revisions=1)
        self.assertEqual(numbers.on_time_pct, 75.0)
        self.assertEqual(numbers.revisions, 1)
        self.assertIsNone(performance(None, 0).on_time_pct)


class AccessTest(unittest.TestCase):
    """Money insights are for the Company Admin only; workers get their own numbers only."""

    def service(self) -> DashboardInsightsService:
        return DashboardInsightsService(
            repository=MagicMock(), finance=FinanceService.__new__(FinanceService)
        )

    def test_manager_cannot_read_admin_money(self) -> None:
        context = MagicMock(role="COMPANY_MANAGER", company_id=uuid4(), user_id=uuid4())
        with self.assertRaises(AuthenticationError):
            self.service().money_series(context)
        with self.assertRaises(AuthenticationError):
            self.service().get_target(context)

    def test_admin_has_no_worker_performance(self) -> None:
        context = MagicMock(role="COMPANY_ADMIN", company_id=uuid4(), user_id=uuid4())
        with self.assertRaises(AuthenticationError):
            self.service().my_performance(context)


if __name__ == "__main__":
    unittest.main()
