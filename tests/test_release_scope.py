# SPDX-License-Identifier: GPL-3.0-or-later
"""What the one-command release check runs: the default set, every cell, and Parseh's pages inside the app."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import release_scope as scope  # noqa: E402

RULES = json.loads((ROOT / "tests/android/pages.json").read_text())


def files(**changes):
    base = {"lib/words.js": "a", "lib/wordpack.py": "b", "lib/books.py": "c", "lib/launcher.py": "d",
            "lib/translit.py": "e", "CHANGELOG.md": "f"}
    base.update(changes)
    return {path: {"sha256": digest} for path, digest in base.items() if digest is not None}


def apk(path, version, manifest_files):
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as z:
        z.writestr(f"parseh-{version}/.parseh-release.json", json.dumps({"version": version, "files": manifest_files}))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("assets/parseh.zip", payload.getvalue())
    return path


class TheChangedFiles(unittest.TestCase):
    def test_are_those_added_removed_or_with_another_sha(self):
        before, after = files(), files(**{"lib/words.js": "A", "lib/new.css": "n", "CHANGELOG.md": None})
        self.assertEqual(scope.changed(before, after), ["CHANGELOG.md", "lib/new.css", "lib/words.js"])

    def test_are_read_from_the_payload_inside_each_apk(self):
        with tempfile.TemporaryDirectory() as root:
            old = apk(Path(root) / "old.apk", "a0.8.5", files())
            new = apk(Path(root) / "new.apk", "a0.8.6", files(**{"lib/launcher.py": "D"}))
            self.assertEqual(scope.changed(scope.manifest(old), scope.manifest(new)), ["lib/launcher.py"])


class ThePagesRule(unittest.TestCase):
    def test_every_suite_that_leaves_the_default_cell_has_its_page_files(self):
        self.assertEqual(set(RULES["suites"]), {"words-device", "words-readings", "words-after", "words-list",
                                                "words-cards", "a085-pages", "launch-device", "work-cards"})
        for suite, globs in RULES["suites"].items():
            self.assertTrue(globs, suite)

    def test_a_words_page_brings_back_the_words_suites(self):
        got = scope.page_suites(["lib/words.js"], RULES)
        self.assertIn("words-device", got["suites_run"])
        self.assertIn("words-cards", got["suites_run"])
        self.assertNotIn("launch-device", got["suites_run"])

    def test_the_list_is_broad_a_builder_counts_too(self):
        # The owner's rule: it may run the suites needlessly, never skip them wrongly.
        self.assertIn("words-device", scope.page_suites(["lib/wordpack.py"], RULES)["suites_run"])

    def test_a_shared_page_file_brings_back_every_pages_suite(self):
        got = scope.page_suites(["lib/appbar.js"], RULES)
        self.assertEqual(sorted(got["suites_run"]), sorted(RULES["suites"]))

    def test_the_device_kit_is_on_every_page_of_the_app(self):
        # Parseh a0.8.8 changed lib/devkit.js (the notices, the folding bar): no suite's list held it.
        for path in ("lib/devkit.js", "lib/devkit.css"):
            self.assertEqual(sorted(scope.page_suites([path], RULES)["suites_run"]), sorted(RULES["suites"]), path)

    def test_the_jobs_bring_back_the_work_cards(self):
        for path in ("lib/syncjobs.py", "lib/jobplace.py", "lib/jobs.js", "lib/stopping.py", "lib/workstate.py"):
            self.assertIn("work-cards", scope.page_suites([path], RULES)["suites_run"], path)
        self.assertNotIn("work-cards", scope.page_suites(["lib/words.js"], RULES)["suites_run"])

    def test_no_page_file_changed_runs_none_and_says_why(self):
        got = scope.page_suites(["CHANGELOG.md", "lib/texparse.py"], RULES)
        self.assertEqual(got["suites_run"], [])
        self.assertIn("no page file", got["reason"])

    def test_no_previous_payload_runs_them_all(self):
        got = scope.page_suites(None, RULES)
        self.assertEqual(sorted(got["suites_run"]), sorted(RULES["suites"]))
        self.assertIn("no previous", got["reason"])

    def test_with_pages_forces_them(self):
        got = scope.page_suites([], RULES, forced=True)
        self.assertEqual(sorted(got["suites_run"]), sorted(RULES["suites"]))
        self.assertIn("--with-pages", got["reason"])


class TheUnits(unittest.TestCase):
    def units(self, which, suites):
        return scope.units({"pages": {"suites_run": suites}, "upgrade": {"from": "android-x-1"}, "cells": {"set": which}})

    def test_the_default_set_runs_the_work_cards_when_the_jobs_changed(self):
        self.assertIn("phone-upright/work-cards", self.units("default", ["work-cards"]))
        self.assertNotIn("phone-upright/work-cards", self.units("default", ["words-list"]))

    def test_no_unit_is_planned_twice(self):
        got = self.units("all-cells", sorted(RULES["suites"]))
        self.assertEqual(len(got), len(set(got)))
        self.assertEqual(len(got), 75)         # build 12's 71 and reading-device in each cell


class TheAppCode(unittest.TestCase):
    GRADLE_BUILD_ONLY = "@@ -10 +10 @@\n-val buildNumber = 11\n+val buildNumber = 12\n"

    def test_a_new_build_number_alone_is_not_a_change_of_the_app(self):
        self.assertEqual(scope.app_changes(["app/build.gradle.kts"], self.GRADLE_BUILD_ONLY), [])

    def test_any_file_under_app_src_is(self):
        self.assertEqual(scope.app_changes(["app/src/main/java/io/parseh/app/Engine.java"], ""),
                         ["app/src/main/java/io/parseh/app/Engine.java"])

    def test_another_line_of_the_build_file_is(self):
        patch = self.GRADLE_BUILD_ONLY + "@@ -40 +40 @@\n-        minSdk = 26\n+        minSdk = 28\n"
        self.assertEqual(scope.app_changes(["app/build.gradle.kts"], patch), ["app/build.gradle.kts"])

    def test_the_cells_follow_the_app_code(self):
        self.assertEqual(scope.cells([], False)["set"], "default")
        self.assertEqual(scope.cells(["app/src/x.java"], False)["set"], "all-cells")
        self.assertIn("app/src/x.java", scope.cells(["app/src/x.java"], False)["reason"])
        self.assertEqual(scope.cells([], True)["set"], "all-cells")
        self.assertEqual(scope.cells(None, False)["set"], "all-cells")


class TheExpectedPasses(unittest.TestCase):
    def test_every_default_unit_has_a_floor(self):
        expected = json.loads((ROOT / "tests/android/expected-passes.json").read_text())
        for unit in (*scope.DEFAULT_UNITS, *scope.LONG_SUITES, *RULES["suites"], "export-recovery"):
            self.assertGreaterEqual(expected.get(unit, 0), 1, unit)

    def test_a_cell_with_notifications_refused_has_its_own_floor(self):
        # Refused, the first job's permission and the tap on its notification are one line, not two.
        import re
        import subprocess
        script = (ROOT / "tools/release-check.sh").read_text()
        function = re.search(r"^expected\(\) \{.*?\}$", script, re.M | re.S).group(0)
        def floor(unit):
            return subprocess.run(["bash", "-c", function + f"\nexpected {unit}"], cwd=ROOT, check=True,
                                  capture_output=True, text=True).stdout.strip()
        said = json.loads((ROOT / "tests/android/expected-passes.json").read_text())
        self.assertEqual(floor("phone-sideways/suite"), str(said["suite"] - 1))
        self.assertEqual(floor("tablet-sideways/suite"), str(said["suite"]))
        self.assertEqual(floor("upgrade"), str(said["upgrade"]))
        self.assertEqual(floor("phone-upright/words-list"), str(said["words-list"]))
        self.assertEqual(floor("phone-upright/a-suite-with-no-count"), "1")

    def test_the_locked_sync_runs_the_first_sync_under_the_lock(self):
        # locked_sync.py runs "visible" INSTEAD of "first", and "visible" needs the notifications one cell refuses.
        line = next(l for l in (ROOT / "tools/release-check.sh").read_text().splitlines() if "locked-sync) args" in l)
        self.assertIn("--lock-case first directions recovery idle)", line)


if __name__ == "__main__":
    unittest.main()
