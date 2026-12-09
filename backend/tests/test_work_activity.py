import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.repositories.team_leave_repository import WorkSchedule
from app.schemas.authentication import AuthContext
from app.services.work_activity_service import ActivityTask, my_work_activity


class WorkActivityTests(unittest.TestCase):
    def test_current_week_crosses_month_boundary_and_counts_each_task_once(self) -> None:
        company_id, actor_id, repeated, second = (uuid4() for _ in range(4))
        now = datetime(2026, 12, 2, 7, tzinfo=timezone.utc)
        context = AuthContext(
            user_id=actor_id,
            company_id=company_id,
            role="COMPANY_EMPLOYEE",
            user_type="company",
            session_id=uuid4(),
            issued_at=now,
            expires_at=now + timedelta(hours=1),
        )
        entries = {
            date(2026, 11, 30): {repeated: ActivityTask(actions=["Started"])},
            date(2026, 12, 1): {
                repeated: ActivityTask(actions=["Submitted"]),
                second: ActivityTask(id=second, title="Second task", actions=["Started"]),
            },
        }
        schedule = WorkSchedule(
            "Asia/Kolkata", ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY")
        )
        with (
            patch(
                "app.services.work_activity_service.TaskService._worker",
                return_value=(company_id, "EMPLOYEE"),
            ),
            patch(
                "app.services.work_activity_service.team_leave_repository.work_schedule",
                return_value=schedule,
            ),
            patch(
                "app.services.work_activity_service.team_leave_repository.approved_full_day_ranges",
                return_value=[],
            ),
            patch("app.services.work_activity_service.datetime") as clock,
            patch("app.services.work_activity_service._worked_dates", return_value=set(entries)),
            patch(
                "app.services.work_activity_service._task_actions", return_value=entries
            ) as task_actions,
        ):
            clock.now.return_value = now
            activity = my_work_activity(context, None, admin=False, summary=False)

        task_actions.assert_called_once_with(
            company_id,
            actor_id,
            False,
            ZoneInfo("Asia/Kolkata"),
            date(2026, 11, 30),
            date(2026, 12, 3),
        )
        self.assertEqual(activity.streak, 2)
        self.assertEqual(activity.days[0].day, date(2026, 12, 1))
        assert activity.week is not None
        self.assertEqual(activity.week.task_count, 2)
        self.assertEqual(activity.week.active_days, 2)
        self.assertEqual([day.task_count for day in activity.week.days], [1, 2, 0, 0, 0, 0, 0])
