# SPDX-License-Identifier: GPL-3.0-or-later
"""The upgrade cell's inputs and verdicts: which build it updates from, and what an update must keep."""
import hashlib
import json
import sys
import tempfile
import types
import unittest
import unittest.mock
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

    def test_a_card_under_the_app_bar_is_scrolled_to_and_not_tapped(self):
        # 28 December 2026, five runs of five: the hub came back scrolled, Studio behind the bar, and the bar was tapped.
        from screen import Node
        screen, _ = self.screen()
        row = {"text": "Studio", "desc": "", "id": "", "cls": "Button", "control": True, "own": True, "enabled": True}
        pages = [[Node.of_page({**row, "box": [16, 0, 396, 80], "covered": True}, (0, 0), 2.5)],
                 [Node.of_page({**row, "box": [16, 300, 396, 460], "covered": False}, (0, 0), 2.5)]]
        swipes, taps = [], []
        screen.nodes = lambda: pages[1 if swipes else 0]
        screen.height, screen.swipe, screen.tap_at = (lambda: 2400), swipes.append, lambda x, y: taps.append((x, y))
        with unittest.mock.patch("time.sleep"):
            screen.tap("Studio")
        self.assertEqual((swipes, taps), ([-1], [(515, 950)]))

    def test_a_page_with_content_below_its_bar_is_not_bare(self):
        screen, opened = self.screen()
        page = self.nodes(("More", "[945,147][1073,273]"), ("Write it yourself", "[42,504][1042,716]"))
        self.assertIsNone(screen.bare(page, 0.0))
        self.assertEqual(opened, [])


class WhatWasKept(unittest.TestCase):
    """The app's files and the page itself both decide; Android's tree, which leaves parts out, never does."""

    ITEM = "upgrade-shared-0123abcd"
    HELD = [cell.STORE + "/parseh/config/prefs.json"]

    def judged(self, files, labels, page=True, tree=()):
        lines, notes = [], []
        made = cell.Cell("emulator-0", cell.Checks(lines.append))
        made.adb = lambda *args, **kwargs: "\n".join(files)
        made.screen.page = types.SimpleNamespace(read=lambda: {} if page else None)
        made.screen.tree = lambda: [types.SimpleNamespace(label=label) for label in tree]
        with unittest.mock.patch.object(cell, "say", notes.append), unittest.mock.patch.object(cell, "TREE_SECONDS", -1):
            made.judge("the item", self.ITEM, labels, "later", "/config/prefs.json")
        return lines, notes, made

    def test_kept_when_the_files_and_the_page_have_it_though_the_tree_leaves_it_out(self):
        lines, notes, made = self.judged(self.HELD, [self.ITEM])
        self.assertEqual([line[:5] for line in lines], ["PASS:", "PASS:"])
        self.assertEqual(made.left_out, ["the item"])
        self.assertTrue(any("left out the item" in note for note in notes))

    def test_a_thing_absent_from_the_files_is_red_whatever_the_page_shows(self):
        self.assertTrue(self.judged([], [self.ITEM], tree=[self.ITEM])[0][0].startswith("FAIL:"))

    def test_a_mention_in_another_store_is_not_keeping_it(self):
        lines = self.judged([cell.STORE + "/parseh/config/drafts.json"], [self.ITEM])[0]
        self.assertTrue(lines[0].startswith("FAIL:"))

    def test_the_sync_log_alone_is_not_keeping_it(self):
        lines = self.judged([cell.STORE + "/parseh/config/sync/log.sqlite-wal"], [self.ITEM])[0]
        self.assertTrue(lines[0].startswith("FAIL:"))

    def test_a_readable_page_without_it_is_red(self):
        self.assertTrue(self.judged(self.HELD, ["Review later"])[0][1].startswith("FAIL:"))

    def test_a_page_that_says_it_has_nothing_is_red_even_when_only_the_tree_read_it(self):
        self.assertTrue(self.judged(self.HELD, ["Nothing flagged yet."], page=False)[0][1].startswith("FAIL:"))

    def test_an_unreadable_page_is_told_as_such_and_not_as_showing_it(self):
        lines, _, made = self.judged(self.HELD, ["Review later"], page=False)
        self.assertIn("decided by the app's files alone", lines[1])
        self.assertFalse(any("the page shows" in line for line in lines))
        self.assertEqual(made.unread, ["the item"])


class WhatArrivedInAField(unittest.TestCase):
    """A text typed through the emulator's keyboard is read back: the exact text goes on, any other is taken out and
    typed again, a bounded number of times, each in the log."""

    def typed(self, start, value, arrivals, adds=False, stuck=False):
        """The field's text at the end, the log and how often it was typed; `arrivals`: what each typing puts in."""
        from screen import Node
        field = types.SimpleNamespace(text=start, whole=False)
        notes, typings, clock, arrivals = [], [], [0.0], iter(arrivals)
        made = cell.Cell("emulator-0", cell.Checks(notes.append))
        s = made.screen

        def nodes():
            return [Node.of_page({"text": field.text, "desc": "", "id": "f", "cls": "EditText", "control": True,
                                  "own": True, "enabled": True, "box": [0, 100, 300, 200], "covered": False}, (0, 0), 1)]

        def text(asked):
            typings.append(asked)
            field.text = ("" if field.whole else field.text) + next(arrivals)
            field.whole = False

        def delete(count):
            if not stuck:
                field.text = "" if field.whole else field.text[:len(field.text) - count]
            field.whole = False

        s.nodes, s.text, s.tap_at = nodes, text, lambda x, y: None
        s.page = types.SimpleNamespace(js=lambda expression: "f")
        s.select_all = lambda: setattr(field, "whole", True)
        s.key = lambda code: delete(1)
        s.adb = lambda *args, **kwargs: delete(args.count("KEYCODE_DEL"))
        with unittest.mock.patch.object(cell, "say", notes.append), \
                unittest.mock.patch("time.sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                unittest.mock.patch("time.monotonic", lambda: clock[0]):
            try:
                made.type_into(lambda n: n.id == "f", value, before=None if adds else s.select_all, adds=adds)
            except AssertionError as error:
                return field.text, notes, typings, str(error)
        return field.text, notes, typings, None

    def test_the_exact_text_is_typed_once_and_says_nothing(self):
        self.assertEqual(self.typed("sdk_phone", "check-1", ["check-1"]), ("check-1", [], ["check-1"], None))

    def test_a_doubled_first_letter_is_cleared_and_typed_again(self):
        text, notes, typings, error = self.typed("sdk_phone", "check-1", ["ccheck-1", "check-1"])
        self.assertEqual((text, len(typings), error), ("check-1", 2, None))
        self.assertIn("try 1 of 4: 'check-1' typed into 'f' arrived as 'ccheck-1'", notes[0])
        self.assertIn("exactly on try 2", notes[1])

    def test_in_a_text_only_what_was_typed_is_taken_out(self):
        text, notes, typings, error = self.typed("# Title\n\n", "draft", ["ddraft", "draft"], adds=True)
        self.assertEqual((text, len(typings), error), ("# Title\n\ndraft", 2, None))
        self.assertIn("arrived as '# Title\\n\\nddraft'", notes[0])

    def test_a_field_that_took_nothing_is_tried_again(self):
        text, notes, typings, error = self.typed("# Title\n", "draft", ["", "draft"], adds=True)
        self.assertEqual((text, len(typings), error), ("# Title\ndraft", 2, None))
        self.assertIn("did not take 'draft'", notes[0])

    def test_never_exact_is_red_after_the_last_try_with_every_try_in_the_log(self):
        text, notes, typings, error = self.typed("", "check-1", ["ccheck-1"] * 9)
        self.assertEqual((text, len(typings), len(notes)), ("ccheck-1", cell.TYPING_TRIES, cell.TYPING_TRIES))
        self.assertIn("exactly in 4 tries; it holds 'ccheck-1'", error)

    def test_a_field_that_cannot_be_cleared_is_red_at_once(self):
        _, _, typings, error = self.typed("# Title\n", "draft", ["ddraft", "draft"], adds=True, stuck=True)
        self.assertEqual(len(typings), 1)
        self.assertIn("could not be cleared", error)

    def test_put_in_wants_the_whole_text_around_it(self):
        self.assertTrue(cell.put_in("ab", "x", "axb"))
        self.assertTrue(cell.put_in("# Title", "draft", "# Title\n\ndraft"))
        self.assertFalse(cell.put_in("# Title", "draft", "# Title\n\nddraft"))
        for other in ("axxb", "ax", "abx!", "ab"):
            self.assertFalse(cell.put_in("ab", "x", other), other)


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
