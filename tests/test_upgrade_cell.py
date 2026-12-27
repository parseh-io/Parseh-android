# SPDX-License-Identifier: GPL-3.0-or-later
"""The upgrade cell's inputs and verdicts: which build it updates from, and what an update must keep."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "android"))
import upgrade_cell as cell  # noqa: E402

DUMPSYS = """Packages:
  Package [io.parseh.app] (8d0e2c5):
    versionCode={code} minSdk=26 targetSdk=36
    versionName=a0.8.{minor} ({code})
    lastUpdateTime=2026-12-24 05:{minute}:42
    signatures=PackageSignatures{{8d0e2c5 version:3, signatures:[{sig}], past signatures:[]}}
      firstInstallTime=2026-12-24 05:06:42
"""


def state(code=10, minor=5, minute="06", sig="3acdc692"):
    return cell.package_state(DUMPSYS.format(code=code, minor=minor, minute=minute, sig=sig))


class ThePreviousBuild(unittest.TestCase):
    TAGS = ["android-a0.8.4-9", "android-a0.8.5-10", "android-a0.8.6-11", "android-a0.8.6-11-rehearsal", "v1"]

    def test_is_the_highest_build_below_the_one_under_check(self):
        self.assertEqual(cell.previous_tag(self.TAGS, 11), "android-a0.8.5-10")
        self.assertEqual(cell.previous_tag(self.TAGS, 12), "android-a0.8.6-11")

    def test_there_is_none_below_the_first(self):
        self.assertIsNone(cell.previous_tag(self.TAGS, 9))

    def kept(self, root, body=b"apk", recorded=None):
        out = Path(root) / "android-a0.8.5-10"
        out.mkdir()
        (out / "app-release-unsigned.apk").write_bytes(body)
        digest = recorded or hashlib.sha256(body).hexdigest()
        (out / "host.json").write_text(json.dumps({"commit": "c" * 40, "unsigned_sha256": digest}))
        return out

    def test_the_kept_unsigned_build_is_used_when_its_record_vouches_for_it(self):
        with tempfile.TemporaryDirectory() as root:
            out = self.kept(root)
            path, source = cell.kept_previous(Path(root), "android-a0.8.5-10")
            self.assertEqual(path, out / "app-release-unsigned.apk")
            self.assertIn("kept unsigned build", source)

    def test_a_kept_build_that_differs_from_its_record_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            self.kept(root, recorded="0" * 64)
            with self.assertRaisesRegex(ValueError, "differs from"):
                cell.kept_previous(Path(root), "android-a0.8.5-10")

    def test_a_missing_kept_build_says_so(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(cell.kept_previous(Path(root), "android-a0.8.5-10"), (None, None))


class TheUpdate(unittest.TestCase):
    def test_reads_the_package_as_android_reports_it(self):
        got = state()
        self.assertEqual(got["versionCode"], 10)
        self.assertEqual(got["versionName"], "a0.8.5 (10)")
        self.assertEqual(got["firstInstallTime"], "2026-12-24 05:06:42")
        self.assertEqual(got["signatures"], "3acdc692")

    def test_an_update_in_place_keeps_the_first_install_and_raises_the_version(self):
        self.assertEqual(cell.update_faults(state(), state(code=11, minor=6, minute="40")), [])

    def test_the_same_version_code_is_not_an_update(self):
        faults = cell.update_faults(state(), state(code=10, minute="40"))
        self.assertTrue(any("versionCode" in fault for fault in faults), faults)

    def test_a_new_first_install_time_means_it_was_reinstalled(self):
        later = cell.package_state(DUMPSYS.format(code=11, minor=6, minute="40", sig="3acdc692")
                                   .replace("firstInstallTime=2026-12-24 05:06:42", "firstInstallTime=2026-12-24 05:40:00"))
        faults = cell.update_faults(state(), later)
        self.assertTrue(any("firstInstallTime" in fault for fault in faults), faults)

    def test_a_missing_package_is_a_fault_not_a_crash(self):
        faults = cell.update_faults(state(), cell.package_state("Unable to find package: io.parseh.app"))
        self.assertTrue(faults)


class TheVersionShown(unittest.TestCase):
    def test_settings_names_the_android_app_and_its_build(self):
        labels = ["About", "Parseh a0.8.5 · the Android app a0.8.5 (10)"]
        self.assertEqual(cell.shown_version(labels), "a0.8.5 (10)")

    def test_none_when_the_line_is_not_there(self):
        self.assertIsNone(cell.shown_version(["About"]))


class TheBarePage(unittest.TestCase):
    """A WebView page whose tree holds its app bar only, for long enough, makes the cell reopen the app."""

    @staticmethod
    def nodes(*rows):
        import xml.etree.ElementTree as ET
        from screen import Node
        made = [Node(ET.Element("node", {"class": "android.webkit.WebView", "text": "Add a document — Parseh",
                                         "bounds": "[0,0][1080,2400]"}))]
        for label, bounds in rows:
            made.append(Node(ET.Element("node", {"class": "android.widget.Button", "text": label, "bounds": bounds})))
        return made

    def screen(self):
        from screen import Screen
        opened = []
        return Screen("emulator-0", log=lambda line: None, reopen=lambda: opened.append(1)), opened

    def test_an_app_bar_alone_is_bare_and_reopens_after_a_while(self):
        import time
        from screen import BARE_SECONDS
        screen, opened = self.screen()
        bar = self.nodes(("Back to Documents", "[7,147][139,273]"), ("More", "[945,147][1073,273]"))
        since = screen.bare(bar, None)
        self.assertIsNotNone(since)
        self.assertEqual(opened, [])
        self.assertIsNone(screen.bare(bar, time.monotonic() - BARE_SECONDS - 1))
        self.assertEqual(opened, [1])

    def test_a_lone_line_below_the_bar_is_still_bare(self):
        # 27 December 2026: "Add a document" was drawn whole, and its tree held the bar and "Step 1 · How" only for 90 s.
        import time
        import xml.etree.ElementTree as ET
        from screen import BARE_SECONDS, Node
        screen, opened = self.screen()
        page = self.nodes(("More", "[945,147][1073,273]")) + [Node(ET.Element("node", {
            "class": "android.widget.TextView", "text": "Step 1 · How", "bounds": "[42,320][234,363]"}))]
        self.assertIsNotNone(screen.bare(page, None))
        self.assertIsNone(screen.bare(page, time.monotonic() - BARE_SECONDS - 1))
        self.assertEqual(opened, [1])

    def test_a_page_with_content_below_its_bar_is_not_bare(self):
        screen, opened = self.screen()
        page = self.nodes(("More", "[945,147][1073,273]"), ("Write it yourself", "[42,504][1042,716]"))
        self.assertIsNone(screen.bare(page, 0.0))
        self.assertEqual(opened, [])


class TheRecordLines(unittest.TestCase):
    def test_every_check_prints_one_pass_or_fail_line(self):
        lines = []
        checks = cell.Checks(lines.append)
        checks.check("kept the book", True)
        checks.check("kept the draft", False, "the editor showed no draft")
        self.assertEqual(lines, ["PASS: kept the book", "FAIL: kept the draft (the editor showed no draft)"])
        self.assertEqual(checks.failed, ["kept the draft"])


if __name__ == "__main__":
    unittest.main()
