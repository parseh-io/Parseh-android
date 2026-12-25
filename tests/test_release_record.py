# SPDX-License-Identifier: GPL-3.0-or-later
"""The release check's record and the signing gate's reading of it (tools/release_record.py, tools/release-check.sh).

Every case runs on a scratch folder. Nothing here builds, starts an emulator or touches a key."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import release_record as rr

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "a" * 40
SHA = "b" * 64
CELLS = ("phone-upright", "phone-sideways", "tablet-upright", "tablet-sideways")
GREEN_LOG = "PASS: the signed production variant launched and displayed the mobile hub.\nPASS: one\nPASS: two\n"
RED_LOG = ("PASS: one\nTraceback (most recent call last):\n  File \"x.py\", line 1\n"
           "subprocess.CalledProcessError: Command '['adb', '-s', 'emulator-5564', 'shell', 'dumpsys', 'power']' "
           "returned non-zero exit status 255.\n"
           "AssertionError: Use a fresh disposable emulator. Already installed: io.parseh.app\n")


def finish_args(out):
    return dict(out=out, variant="release", payload=SHA, tag="android-a0.8.7-12", commit=COMMIT,
                unsigned=SHA, debug="c" * 64)


class Scratch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "android-a0.8.7-12"
        (self.out / "cells").mkdir(parents=True)

    def log(self, name, text):
        path = self.out / "cells" / (name.replace("/", "__") + ".log")
        path.write_text(text)
        return path

    def cell(self, name, result, text):
        rr.cell(self.out, name, result, self.log(name, text))

    def record(self):
        return json.loads((self.out / "record.json").read_text())


class TheRecord(Scratch):
    def test_host_only_is_never_called_pass(self):
        rr.begin(self.out, "host-only", COMMIT)
        rr.finish(**finish_args(self.out))
        record = self.record()
        self.assertEqual(record["result"], "host-only")
        self.assertEqual(record["device_cells"], "not run")

    def test_four_green_cells_pass_with_their_counts(self):
        rr.begin(self.out, "full", COMMIT)
        for name in CELLS:
            self.cell(name, "pass", GREEN_LOG)
        rr.finish(**finish_args(self.out))
        record = self.record()
        self.assertEqual((record["result"], record["device_cells"], record["retries"]), ("pass", "passed", 0))
        self.assertEqual(record["attempts"][0]["cells"]["phone-upright"]["passes"], 3)

    def test_a_red_cell_writes_no_record_and_keeps_its_cause(self):
        rr.begin(self.out, "full", COMMIT)
        for name in CELLS[1:]:
            self.cell(name, "pass", GREEN_LOG)
        self.cell(CELLS[0], "fail", RED_LOG)
        with self.assertRaises(rr.RecordError):
            rr.finish(**finish_args(self.out))
        self.assertFalse((self.out / "record.json").exists())
        red = rr.attempts(self.out)[0]["cells"]["phone-upright"]["red"]
        self.assertIn("dumpsys', 'power']' returned non-zero exit status 255", red[0])
        self.assertIn("Already installed", red[-1])

    def test_a_retry_shows_in_the_record_with_its_red_and_its_cause(self):
        rr.begin(self.out, "full", COMMIT)
        for name in CELLS[1:]:
            self.cell(name, "pass", GREEN_LOG)
        self.cell(CELLS[0], "fail", RED_LOG)
        rr.begin(self.out, "retry", COMMIT, cause="adb lost the emulator during locked-sync's first screen-off")
        self.cell(CELLS[0], "pass", GREEN_LOG)
        rr.finish(**finish_args(self.out))
        record = self.record()
        self.assertEqual((record["result"], record["retries"]), ("pass", 1))
        first, second = record["attempts"]
        self.assertEqual(first["cells"]["phone-upright"]["result"], "fail")
        self.assertEqual(second["mode"], "retry")
        self.assertIn("adb lost", second["cause"])
        self.assertEqual(list(second["cells"]), ["phone-upright"])

    def test_at_most_one_retry_and_never_without_a_cause(self):
        rr.begin(self.out, "full", COMMIT)
        self.cell(CELLS[0], "fail", RED_LOG)
        with self.assertRaisesRegex(rr.RecordError, "cause"):
            rr.begin(self.out, "retry", COMMIT, cause="  ")
        rr.begin(self.out, "retry", COMMIT, cause="adb lost the emulator")
        self.cell(CELLS[0], "fail", RED_LOG)
        with self.assertRaisesRegex(rr.RecordError, "one retry"):
            rr.begin(self.out, "retry", COMMIT, cause="adb lost it again")

    def test_a_retry_needs_a_full_attempt_of_the_same_commit(self):
        with self.assertRaisesRegex(rr.RecordError, "Nothing to retry"):
            rr.begin(self.out, "retry", COMMIT, cause="x")
        rr.begin(self.out, "host-only", COMMIT)
        with self.assertRaisesRegex(rr.RecordError, "Nothing to retry"):
            rr.begin(self.out, "retry", COMMIT, cause="x")

    def test_a_subject_not_reached_is_listed_not_counted(self):
        rr.begin(self.out, "full", COMMIT)
        for name in CELLS:
            self.cell(name, "pass", GREEN_LOG + "UNCHECKED: the mark in a look-up sheet not reached on the device\n")
        rr.finish(**finish_args(self.out))
        record = self.record()
        self.assertEqual(record["attempts"][0]["cells"]["tablet-sideways"]["passes"], 3)
        self.assertEqual(record["unchecked"], {"the mark in a look-up sheet not reached on the device": list(CELLS)})


class TheSigningGate(Scratch):
    def write(self, **fields):
        record = dict(result="pass", device_cells="passed", commit=COMMIT, unsigned_sha256=SHA, retries=0,
                      attempts=[{"n": 1, "mode": "full"}], unchecked={})
        record.update(fields)
        path = self.out / "record.json"
        path.write_text(json.dumps(record))
        return path

    def test_a_passing_record_is_named(self):
        said = rr.verify(self.write(), COMMIT, SHA)
        self.assertIn("four device cells passed", said)

    def test_a_host_only_record_is_refused_unless_asked_for(self):
        path = self.write(result="host-only", device_cells="not run")
        with self.assertRaisesRegex(rr.RecordError, "host-only"):
            rr.verify(path, COMMIT, SHA)
        self.assertIn("NO device", rr.verify(path, COMMIT, SHA, accept_host_only=True))

    def test_the_old_host_only_record_that_said_pass_is_refused(self):
        # Build 11's record: result "pass" with device_cells "not run".
        with self.assertRaisesRegex(rr.RecordError, "not run"):
            rr.verify(self.write(device_cells="not run"), COMMIT, SHA, accept_host_only=True)

    def test_a_full_record_from_before_the_host_only_switch_is_named_as_such(self):
        # Builds 5-10: result "pass" and no device_cells field; --host-only did not exist before build 11.
        path = self.write()
        record = json.loads(path.read_text())
        for field in ("device_cells", "retries", "attempts", "unchecked"):
            del record[field]
        path.write_text(json.dumps(record))
        self.assertIn("before a0.8.7", rr.verify(path, COMMIT, SHA))

    def test_another_commit_or_apk_is_refused(self):
        with self.assertRaises(rr.RecordError):
            rr.verify(self.write(), "d" * 40, SHA)
        with self.assertRaises(rr.RecordError):
            rr.verify(self.write(), COMMIT, "e" * 64)

    def test_a_retry_and_what_was_not_reached_are_said(self):
        said = rr.verify(self.write(retries=1, attempts=[{"n": 1, "mode": "full"},
                                                          {"n": 2, "mode": "retry", "cause": "adb lost it"}],
                                    unchecked={"the job card": ["phone-upright"]}), COMMIT, SHA)
        self.assertIn("adb lost it", said)
        self.assertIn("the job card", said)


class TheJUnitVerdict(unittest.TestCase):
    def folder(self, *reports):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        for i, text in enumerate(reports):
            (path / f"TEST-{i}.xml").write_text(text)
        return path

    def test_no_report_is_red(self):
        with self.assertRaisesRegex(rr.RecordError, "no test report"):
            rr.junit(self.folder())

    def test_no_test_is_red(self):
        with self.assertRaisesRegex(rr.RecordError, "no test ran"):
            rr.junit(self.folder('<testsuite tests="0" skipped="0" failures="0" errors="0"></testsuite>'))

    def test_a_skip_is_red(self):
        with self.assertRaisesRegex(rr.RecordError, "skipped"):
            rr.junit(self.folder('<testsuite tests="1" skipped="1" failures="0" errors="0">'
                                 '<testcase name="a"><skipped/></testcase></testsuite>'))

    def test_a_failure_is_red(self):
        with self.assertRaisesRegex(rr.RecordError, "failed"):
            rr.junit(self.folder('<testsuite tests="1" skipped="0" failures="1" errors="0">'
                                 '<testcase name="a"><failure/></testcase></testsuite>'))

    def test_tests_that_ran_are_green(self):
        self.assertEqual(rr.junit(self.folder('<testsuite tests="6" skipped="0" failures="0" errors="0">'
                                              + '<testcase name="a"/>' * 6 + '</testsuite>')), 6)


class TheReleaseCheckArguments(unittest.TestCase):
    def run_check(self, *args):
        return subprocess.run(["bash", str(ROOT / "tools/release-check.sh"), *args], capture_output=True, text=True)

    def test_a_retry_needs_its_cause(self):
        done = self.run_check("--retry", "android-a0.8.7-12")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("--cause", done.stderr)

    def test_a_retry_and_host_only_together_are_refused(self):
        done = self.run_check("--retry", "--cause", "adb lost it", "--host-only", "android-a0.8.7-12")
        self.assertEqual(done.returncode, 2, done.stderr)


class TheSigningScriptArguments(unittest.TestCase):
    def test_usage_names_the_host_only_switch(self):
        done = subprocess.run(["bash", str(ROOT / "tools/sign-candidate.sh")], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("--accept-host-only", done.stderr)


class TheSoftPassesAreNamed(unittest.TestCase):
    def test_no_suite_prints_note_and_passes(self):
        # A subject a suite does not reach is printed as UNCHECKED, which the record lists apart from the PASS count.
        for path in sorted((ROOT / "tests/android").glob("*.py")):
            text = path.read_text()
            with self.subTest(path=path.name):
                self.assertFalse('print(f"NOTE:' in text or 'print("NOTE:' in text, path.name + " prints NOTE and passes")


if __name__ == "__main__":
    unittest.main()


class TheDefaultSet(Scratch):
    """The one command's default set: one emulator, its units planned at the start, each held to its PASS floor."""
    UNITS = ("release-smoke", "upgrade", "phone-upright/locked-sync", "phone-upright/suite")

    def begin(self):
        rr.begin(self.out, "full", COMMIT, plan=list(self.UNITS), scope={"cells": {"set": "default", "reason": "no app code"}})

    def test_passes_when_every_planned_unit_passed(self):
        self.begin()
        for name in self.UNITS:
            self.cell(name, "pass", GREEN_LOG)
        rr.finish(**finish_args(self.out))
        record = self.record()
        self.assertEqual((record["result"], record["device_cells"], record["set"]), ("pass", "passed", "default"))
        self.assertEqual(record["scope"]["cells"]["reason"], "no app code")
        verdict = rr.verify(self.out / "record.json", COMMIT, SHA)
        self.assertIn("the default set passed on one emulator", verdict)
        self.assertIn("no app code", verdict)

    def test_a_planned_unit_not_run_is_red(self):
        self.begin()
        for name in self.UNITS[:-1]:
            self.cell(name, "pass", GREEN_LOG)
        with self.assertRaisesRegex(rr.RecordError, "phone-upright/suite"):
            rr.finish(**finish_args(self.out))

    def test_fewer_pass_lines_than_the_floor_is_red(self):
        self.begin()
        rr.cell(self.out, "phone-upright/suite", "pass", self.log("suite", "PASS: one\n"), expected=28)
        entry = rr.attempts(self.out)[-1]["cells"]["phone-upright/suite"]
        self.assertEqual(entry["result"], "fail")
        self.assertIn("1 PASS line(s) of the 28 expected", entry["red"][0])

    def test_a_retry_reruns_the_units_of_the_plan(self):
        self.begin()
        for name in self.UNITS[:-1]:
            self.cell(name, "pass", GREEN_LOG)
        self.cell("phone-upright/suite", "fail", RED_LOG)
        rr.begin(self.out, "retry", COMMIT, "adb lost the emulator")
        self.assertEqual(rr.pending(self.out), ["phone-upright/suite"])
        self.cell("phone-upright/suite", "pass", GREEN_LOG)
        rr.finish(**finish_args(self.out))
        self.assertEqual(self.record()["result"], "pass")

    def test_a_unit_name_must_be_a_cell_or_a_cells_suite(self):
        self.begin()
        with self.assertRaises(rr.RecordError):
            rr.cell(self.out, "../escape", "pass", self.log("x", GREEN_LOG))


class ThePlanAfterTheBuild(Scratch):
    def test_the_first_attempt_is_planned_once_from_scope_json(self):
        rr.begin(self.out, "full", COMMIT)
        rr.plan(self.out, {"units": ["release-smoke", "phone-upright/suite"], "cells": {"set": "default"}})
        self.assertEqual(rr.pending(self.out), ["release-smoke", "phone-upright/suite"])
        with self.assertRaises(rr.RecordError):
            rr.plan(self.out, {"units": ["release-smoke"]})
        self.cell("release-smoke", "pass", GREEN_LOG)
        self.assertEqual(rr.latest_result(self.out, "release-smoke"), "pass")
        self.assertIsNone(rr.latest_result(self.out, "phone-upright/suite"))


class TheBusyComputer(Scratch):
    """Above the load limit the device tier is not run: never a red, never a pass, and the one retry is kept."""

    def begin(self):
        rr.begin(self.out, "full", COMMIT)
        rr.plan(self.out, {"units": ["release-smoke", "phone-upright/suite"], "cells": {"set": "default"}})

    def test_a_busy_computer_records_not_run_and_cannot_be_signed(self):
        self.begin()
        rr.busy(self.out, 25.8, 12, **{k: v for k, v in finish_args(self.out).items() if k != "out"})
        record = self.record()
        self.assertEqual(record["result"], "not run")
        self.assertEqual(record["device_cells"], "not run: the computer was busy (load 25.8, limit 12)")
        with self.assertRaisesRegex(rr.RecordError, "the computer was busy"):
            rr.verify(self.out / "record.json", COMMIT, SHA, accept_host_only=True)

    def test_a_resume_after_a_busy_stop_is_not_the_retry(self):
        self.begin()
        rr.busy(self.out, 25.8, 12, **{k: v for k, v in finish_args(self.out).items() if k != "out"})
        rr.begin(self.out, "resume", COMMIT)
        self.assertEqual(rr.pending(self.out), ["release-smoke", "phone-upright/suite"])
        self.cell("release-smoke", "pass", GREEN_LOG)
        self.cell("phone-upright/suite", "fail", RED_LOG)
        rr.begin(self.out, "retry", COMMIT, "adb lost the emulator")   # the one retry is still there
        self.cell("phone-upright/suite", "pass", GREEN_LOG)
        rr.finish(**finish_args(self.out))
        self.assertEqual((self.record()["result"], self.record()["retries"]), ("pass", 1))

    def test_a_resume_needs_a_busy_stop(self):
        self.begin()
        with self.assertRaisesRegex(rr.RecordError, "busy"):
            rr.begin(self.out, "resume", COMMIT)


class TheEnvironmentsReds(Scratch):
    DEVICE_LOG = ("12-25 14:16:55.589   770  1950 E ActivityManager: ANR in com.android.systemui\n"
                  "12-25 14:17:53.594   770  4134 E ActivityManager: ANR in com.google.android.dialer\n"
                  "12-25 14:18:01.000   770  4134 E ActivityManager: ANR in io.parseh.app (io.parseh.app/.MainActivity)\n")

    def test_system_apps_not_responding_are_read_from_the_device_log(self):
        self.assertEqual(rr.system_anrs(self.DEVICE_LOG.splitlines()), ["com.android.systemui", "com.google.android.dialer"])

    def test_a_red_beside_a_system_apps_anr_is_the_environments(self):
        rr.begin(self.out, "full", COMMIT)
        rr.plan(self.out, {"units": ["phone-upright/suite"], "cells": {"set": "default"}})
        device = self.out / "cells" / "window.logcat"
        device.write_text(self.DEVICE_LOG)
        rr.cell(self.out, "phone-upright/suite", "fail", self.log("phone-upright/suite", RED_LOG), device_log=device)
        entry = rr.attempts(self.out)[-1]["cells"]["phone-upright/suite"]
        self.assertEqual(entry["environment"], ["com.android.systemui", "com.google.android.dialer"])
        with self.assertRaisesRegex(rr.RecordError, r"the environment's: phone-upright/suite \(ANR in com.android.systemui"):
            rr.finish(**finish_args(self.out))

    def test_a_window_line_names_no_package(self):
        line = "I WindowManager: ANR in Window{80ac9d3 u0 com.google.android.documentsui/...PickActivity}. Reason:..."
        self.assertEqual(rr.system_anrs([line]), [])

    def test_the_apps_own_anr_is_not_the_environments(self):
        self.assertEqual(rr.system_anrs(["E ActivityManager: ANR in io.parseh.app:engine"]), [])
