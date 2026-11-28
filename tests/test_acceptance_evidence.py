# SPDX-License-Identifier: GPL-3.0-or-later
"""The publication gate must bind emulator results to the original APKs."""
from contextlib import redirect_stdout
from copy import deepcopy
import importlib.util
import io
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

script = Path(__file__).resolve().parents[1] / ".github/workflows/acceptance-evidence.py"
spec = importlib.util.spec_from_file_location("acceptance_evidence", script)
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)

TAG = "android-a0.7.1-1"
DIGEST = "a" * 64
COMMIT = "b" * 40
REPO = {"id": 1, "full_name": "parseh-io/Parseh-android"}


def job(name, number):
    return {"name": name, "id": number, "run_attempt": 1, "status": "completed", "conclusion": "success"}


class Gate(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, GITHUB_REPOSITORY=REPO["full_name"], DEFAULT_BRANCH="main",
                                     GITHUB_SHA=COMMIT))
        self.enterContext(redirect_stdout(io.StringIO()))
        run = dict(id=10, path=".github/workflows/app.yml", workflow_id=1, event="push", head_branch=TAG,
                   head_sha=COMMIT, repository=REPO, head_repository=REPO, run_attempt=1, status="completed",
                   conclusion="failure")
        retest = dict(run, id=20, workflow_id=2, event="workflow_dispatch", head_branch="main", conclusion="success",
                      path=".github/workflows/retest.yml", display_title=f"Retest {TAG} from 10 ({DIGEST})",
                      run_number=4, created_at="2026-11-28T12:00:00Z")
        self.data = {
            "git/ref/tags/" + TAG: {"object": {"type": "commit", "sha": COMMIT}},
            "actions/runs/10": run, "actions/runs/20": retest,
            "actions/workflows/app.yml": {"id": 1}, "actions/workflows/retest.yml": {"id": 2},
            "actions/runs/10/artifacts": {"artifacts": [
                {"id": i, "name": name, "digest": "sha256:" + DIGEST, "expired": False}
                for i, name in enumerate(sorted(evidence.ARTIFACTS), 1)]},
            "actions/runs/10/jobs": {"jobs": [job(k, i) for i, k in enumerate(sorted(evidence.BUILD_JOBS | evidence.CELLS))]},
            "actions/workflows/retest.yml/runs": {"workflow_runs": [retest]},
        }
        self.enterContext(patch.object(evidence, "api", side_effect=lambda p: self.data[urlsplit(p).path]))
        self.enterContext(patch.object(evidence.subprocess, "run"))
        fingerprint = evidence.candidate(TAG, "10", DIGEST)[3]
        self.rows = [job("Devices / " + cell, i) for i, cell in enumerate(sorted(evidence.CELLS))]
        self.rows.append(job("Accepted candidate " + fingerprint, 5))
        self.data["actions/runs/20/attempts/1/jobs"] = {"jobs": self.rows}

    def verify(self, retest=True):
        args = ["gate", "verify", TAG, "10", DIGEST]
        if retest:
            args.extend(["--retest-run", "20"])
        with patch.object(sys, "argv", args):
            evidence.main()

    def test_all_cells_and_candidate_receipt(self):
        self.verify()
        with self.assertRaises(SystemExit):
            self.verify(retest=False)
        self.data["actions/runs/10"]["conclusion"] = "success"
        self.verify(retest=False)

    def test_missing_failed_or_skipped_cell(self):
        first = self.rows.pop(0)
        with self.assertRaises(SystemExit):
            self.verify()
        self.rows.append(first)
        for state in ("failure", "skipped", "cancelled"):
            first["conclusion"] = state
            with self.subTest(state=state), self.assertRaises(SystemExit):
                self.verify()

    def test_artifact_regenerated_under_same_name(self):
        self.data["actions/runs/10/artifacts"]["artifacts"][0]["id"] += 20
        with self.assertRaisesRegex(SystemExit, "another candidate"):
            self.verify()

    def test_ineligible_build_or_retest(self):
        fields = [("git/ref/tags/" + TAG, "object", {"type": "commit", "sha": "0" * 40}),
                  ("actions/runs/10", "run_attempt", 2), ("actions/runs/20", "head_branch", "other"),
                  ("actions/runs/20", "workflow_id", 9), ("actions/runs/20", "conclusion", "cancelled")]
        for path, key, value in fields:
            with self.subTest(key=key), patch.dict(self.data[path], {key: value}), self.assertRaises(SystemExit):
                self.verify()
        build = next(j for j in self.data["actions/runs/10/jobs"]["jobs"] if j["name"] == "Compare unsigned release builds")
        build["conclusion"] = "failure"
        with self.assertRaisesRegex(SystemExit, "candidate job"):
            self.verify()

    def test_superseded_retest(self):
        latest = deepcopy(self.data["actions/runs/20"])
        latest.update(run_number=5, conclusion="failure")
        self.data["actions/workflows/retest.yml/runs"]["workflow_runs"].append(latest)
        with self.assertRaisesRegex(SystemExit, "newer retest"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
