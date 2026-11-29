"""The Admin's Earnings page (owner request 2026-11-28), using the owner's own example: a client
pays ₹700 a video, a manager gets ₹300 commission a video, an employee is on a monthly salary
and the Admin does some videos too."""

import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.repositories.finance_repository import TeamWorkRow
from app.repositories.task_repository import PersonRow
from app.schemas.production import PeriodResponse
from app.services.production_rules import SalaryRate
from app.services.team_earnings import build_team_earnings

MANAGER, EMPLOYEE, ADMIN = uuid4(), uuid4(), uuid4()


def video(day: int, who: object, role: str, commission: str = "0") -> TeamWorkRow:
    return TeamWorkRow(
        task_id=uuid4(),
        number=day,
        day=date(2026, 11, day),
        title=f"Reel {day}",
        client_name="Vikas Gupta",
        service_name="Reel",
        person_id=who,  # type: ignore[arg-type]
        person_name={MANAGER: "Suresh", EMPLOYEE: "Ravi", ADMIN: "Adverse Admin"}[who],  # type: ignore[index]
        person_role=role,
        value=Decimal("700"),
        commission=Decimal(commission),
    )


class TeamEarningsTest(unittest.TestCase):
    def build(self) -> object:
        rows = [video(day, MANAGER, "MANAGER", "300") for day in range(1, 11)]
        rows += [video(day, EMPLOYEE, "EMPLOYEE") for day in range(1, 11)]
        rows.append(video(5, ADMIN, "ADMIN"))
        return build_team_earnings(
            period=PeriodResponse(period="custom", start=date(2026, 11, 1), end=date(2026, 11, 10)),
            currency="INR",
            rows=rows,
            staff=[
                PersonRow(MANAGER, "Suresh", "MANAGER", "MGR-1", "s@x.in"),
                PersonRow(EMPLOYEE, "Ravi", "EMPLOYEE", "EMP-1", "r@x.in"),
            ],
            # ₹30,000 a month = ₹1,000 a day in November.
            salaries={EMPLOYEE: [SalaryRate(Decimal("30000"), date(2026, 1, 1), None)]},
            today=date(2026, 11, 10),
        )

    def test_owner_example_manager_employee_and_admin(self) -> None:
        result = self.build()
        people = {person.name: person for person in result.people}  # type: ignore[attr-defined]
        suresh, ravi, me = people["Suresh"], people["Ravi"], people["Adverse Admin"]
        # Manager: 10 × ₹700 = ₹7,000 in, 10 × ₹300 = ₹3,000 to him, ₹4,000 kept.
        self.assertEqual(
            (suresh.videos, suresh.value, suresh.pay), (10, Decimal("7000.00"), Decimal("3000.00"))
        )
        self.assertEqual((suresh.pay_kind, suresh.profit), ("COMMISSION", Decimal("4000.00")))
        # Employee: ₹7,000 in, salary for the 10 days ₹10,000, so ₹3,000 less than it cost.
        self.assertEqual(
            (ravi.value, ravi.pay, ravi.pay_kind),
            (Decimal("7000.00"), Decimal("10000.00"), "SALARY"),
        )
        self.assertEqual(ravi.profit, Decimal("-3000.00"))
        # Admin: the whole video is profit.
        self.assertEqual(
            (me.role, me.value, me.pay, me.profit),
            ("ADMIN", Decimal("700.00"), Decimal("0.00"), Decimal("700.00")),
        )
        self.assertEqual([person.role for person in result.people], ["ADMIN", "MANAGER", "EMPLOYEE"])  # type: ignore[attr-defined]

    def test_totals_and_daily_graph(self) -> None:
        result = self.build()
        self.assertEqual(result.videos, 21)  # type: ignore[attr-defined]
        self.assertEqual(result.value, Decimal("14700.00"))  # type: ignore[attr-defined]
        self.assertEqual(result.team_pay, Decimal("13000.00"))  # type: ignore[attr-defined]
        self.assertEqual(result.profit, Decimal("1700.00"))  # type: ignore[attr-defined]
        self.assertEqual((result.own_work, result.own_videos), (Decimal("700.00"), 1))  # type: ignore[attr-defined]
        self.assertEqual(result.bucket, "day")  # type: ignore[attr-defined]
        self.assertEqual(len(result.points), 10)  # type: ignore[attr-defined]
        day_five = result.points[4]  # type: ignore[attr-defined]
        # Day 5: three videos (₹2,100) in; ₹300 commission + ₹1,000 salary out.
        self.assertEqual(
            (day_five.value, day_five.pay, day_five.profit),
            (Decimal("2100.00"), Decimal("1300.00"), Decimal("800.00")),
        )
        self.assertEqual(sum(point.profit for point in result.points), result.profit)  # type: ignore[attr-defined]

    def test_week_wise_profit(self) -> None:
        # Owner request 2026-11-29: the same numbers grouped by week.
        from app.services import team_earnings

        result = team_earnings.build_team_earnings(
            period=PeriodResponse(period="custom", start=date(2026, 11, 1), end=date(2026, 11, 10)),
            currency="INR",
            rows=[video(day, MANAGER, "MANAGER", "300") for day in range(1, 11)],
            staff=[],
            salaries={},
            today=date(2026, 11, 10),
            bucket="week",
        )
        self.assertEqual(result.bucket, "week")
        # 26 Oct (Mon) week holds 1 Nov; 2 Nov week holds 2-8; 9 Nov week holds 9-10.
        self.assertEqual(
            [point.start for point in result.points],
            [date(2026, 10, 26), date(2026, 11, 2), date(2026, 11, 9)],
        )
        self.assertEqual(
            [point.profit for point in result.points],
            [Decimal("400.00"), Decimal("2800.00"), Decimal("800.00")],
        )

    def test_only_the_admin_can_open_it(self) -> None:
        from datetime import datetime, timezone

        from app.schemas.authentication import AuthContext
        from app.schemas.production import PeriodQuery
        from app.services.authentication_service import AuthenticationError
        from app.services.finance_service import FinanceService

        now = datetime(2026, 11, 28, tzinfo=timezone.utc)
        service = FinanceService.__new__(FinanceService)
        for role in ("COMPANY_MANAGER", "COMPANY_EMPLOYEE", "COMPANY_CLIENT"):
            context = AuthContext(
                user_id=uuid4(),
                role=role,
                company_id=uuid4(),
                user_type="company",
                session_id=uuid4(),
                issued_at=now,
                expires_at=now,
            )
            with self.assertRaises(AuthenticationError) as denied:
                service.team_earnings(context, PeriodQuery())
            self.assertEqual(denied.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
