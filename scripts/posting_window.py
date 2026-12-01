"""Exit 1 when a restart now would skip a scheduled post or reminder.

The bot schedules posts with in-process sleeps, so a restart within a few minutes of the
posting or reminder time makes it wait a full week for the next one. Deploys check this first.
"""

import datetime
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MINUTES_BEFORE = 5
MINUTES_AFTER = 5


def scheduled_moments(config, now):
    moments = [("chore post", config["posting_day"], config["posting_time"])]
    reminders = config.get("reminders", {})
    if reminders.get("enabled", True):
        moments.append(("reminder", reminders.get("day", "Friday"), reminders.get("time", "18:00")))

    for name, day_name, time_str in moments:
        hour, minute = map(int, time_str.split(":"))
        moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        yield name, moment + datetime.timedelta(days=DAYS.index(day_name) - now.weekday())


def main():
    config_path = Path(__file__).resolve().parent.parent / "config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        now = datetime.datetime.now(ZoneInfo(config["timezone"]))
        moments = list(scheduled_moments(config, now))
    except (OSError, ValueError, KeyError) as error:
        # not being able to tell must not block deploys forever
        print(f"posting window check skipped: {error}")
        return 0

    for name, moment in moments:
        minutes_from_moment = (now - moment).total_seconds() / 60
        if -MINUTES_BEFORE <= minutes_from_moment <= MINUTES_AFTER:
            print(f"too close to the scheduled {name} at {moment:%A %H:%M %Z}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
