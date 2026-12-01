import datetime
import importlib.util
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "posting_window.py"
ZONE = ZoneInfo("Europe/Bratislava")
CONFIG = {
    "posting_day": "Monday",
    "posting_time": "9:00",
    "timezone": "Europe/Bratislava",
    "reminders": {"enabled": True, "day": "Friday", "time": "11:00"},
}


def load_script():
    spec = importlib.util.spec_from_file_location("posting_window", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PostingWindowTest(unittest.TestCase):
    def setUp(self):
        self.module = load_script()

    def minutes_to_nearest_moment(self, now):
        return min(abs((now - moment).total_seconds()) / 60
                   for _, moment in self.module.scheduled_moments(CONFIG, now))

    def test_monday_morning_post_is_found(self):
        now = datetime.datetime(2026, 11, 30, 9, 2, tzinfo=ZONE)
        moments = dict(self.module.scheduled_moments(CONFIG, now))
        self.assertEqual(datetime.datetime(2026, 11, 30, 9, 0, tzinfo=ZONE), moments["chore post"])

    def test_friday_reminder_is_found_from_any_weekday(self):
        now = datetime.datetime(2026, 12, 2, 20, 0, tzinfo=ZONE)
        moments = dict(self.module.scheduled_moments(CONFIG, now))
        self.assertEqual(datetime.datetime(2026, 12, 4, 11, 0, tzinfo=ZONE), moments["reminder"])

    def test_quiet_time_is_far_from_every_moment(self):
        now = datetime.datetime(2026, 12, 2, 20, 0, tzinfo=ZONE)
        self.assertGreater(self.minutes_to_nearest_moment(now), self.module.MINUTES_BEFORE)

    def test_minutes_after_post_is_inside_window(self):
        now = datetime.datetime(2026, 11, 30, 9, 3, tzinfo=ZONE)
        self.assertLessEqual(self.minutes_to_nearest_moment(now), self.module.MINUTES_AFTER)

    def test_disabled_reminders_are_not_a_moment(self):
        config = {**CONFIG, "reminders": {"enabled": False}}
        now = datetime.datetime(2026, 12, 2, 20, 0, tzinfo=ZONE)
        names = [name for name, _ in self.module.scheduled_moments(config, now)]
        self.assertEqual(["chore post"], names)


if __name__ == "__main__":
    unittest.main()
