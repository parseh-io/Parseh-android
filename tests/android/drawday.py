# SPDX-License-Identifier: GPL-3.0-or-later
"""The day the Words door draws by, on the device.

Parseh seeds the kind of a word's exercise by the word, the device's date and its answers, so one card is a sentence
one day and a match the next. Parseh's own suites draw as on one day (its tests/lib/drawday.py, DAY); on the device the
engine is the app's own and is not touched: Android's clock says that day while the card is drawn, every kind of
exercise left on, and the true time again after it.
"""
import time
from contextlib import contextmanager
from datetime import datetime, timezone

DAY = "2026-12-05"          # Parseh's tests/lib/drawday.py: the same cards as its suites


@contextmanager
def drawn_as_on(target, day=DAY):
    """Android's date is `day` inside, at noon UTC so that it is that day in the emulator's time zone too."""
    original = int(target.adb("shell", "date", "+%s"))
    auto = target.adb("shell", "settings", "get", "global", "auto_time")
    start = time.monotonic()

    def clock(epoch):
        target.adb("shell", "cmd", "alarm", "set-time", str(int(epoch * 1000)))
    target.adb("shell", "settings", "put", "global", "auto_time", "0")
    try:
        clock(datetime.fromisoformat(day).replace(hour=12, tzinfo=timezone.utc).timestamp())
        said = target.adb("shell", "date", "+%F")
        assert said == day, f"Android's date is {said}, not {day}"
        yield
    finally:
        clock(original + time.monotonic() - start)
        if auto == "null":
            target.adb("shell", "settings", "delete", "global", "auto_time")
        else:
            target.adb("shell", "settings", "put", "global", "auto_time", auto)
