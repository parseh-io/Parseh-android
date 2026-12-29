# SPDX-License-Identifier: GPL-3.0-or-later
"""The day a card is drawn by on the device: set for the draw, and the true time and setting put back after it."""
import sys
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "android"))
import drawday  # noqa: E402

NOW = 1798560000        # 29 December 2026, 16:00 UTC


class Device:
    """Android's clock and its network-time setting, as adb answers for them."""

    def __init__(self, auto="1", stuck=False):
        self.now, self.auto, self.stuck = NOW, auto, stuck

    def adb(self, *args):
        if args[1:3] == ("cmd", "alarm") and not self.stuck:
            self.now = int(args[-1]) // 1000
        elif args[1:3] == ("settings", "put"):
            self.auto = args[-1]
        elif args[1:3] == ("settings", "delete"):
            self.auto = "null"
        elif args[1:3] == ("settings", "get"):
            return self.auto
        elif args[1] == "date":
            at = datetime.fromtimestamp(self.now, timezone.utc)
            return str(self.now) if args[2] == "+%s" else at.strftime("%Y-%m-%d")
        return ""


class TheDrawnDay(unittest.TestCase):
    def setUp(self):
        clock = [0.0]
        self.clock = clock
        patch = unittest.mock.patch("drawday.time.monotonic", lambda: clock[0])
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_day_inside_and_the_true_time_after(self):
        for auto in ("1", "0", "null"):
            device = Device(auto)
            self.clock[0] = 0.0
            with drawday.drawn_as_on(device):
                self.assertEqual(device.adb("shell", "date", "+%F"), "2026-12-05")
                self.assertEqual(device.auto, "0", "Android would take the network's time back")
                self.clock[0] += 7
            self.assertEqual((device.now, device.auto), (NOW + 7, auto))

    def test_a_failure_inside_puts_the_time_back_too(self):
        device = Device()
        with self.assertRaisesRegex(AssertionError, "no line"):
            with drawday.drawn_as_on(device):
                raise AssertionError("no line")
        self.assertEqual((device.now, device.auto), (NOW, "1"))

    def test_a_device_that_keeps_its_date_is_red(self):
        device = Device(stuck=True)
        with self.assertRaisesRegex(AssertionError, "not 2026-12-05"):
            with drawday.drawn_as_on(device):
                self.fail("the card was drawn on another day")
        self.assertEqual(device.auto, "1")


if __name__ == "__main__":
    unittest.main()
