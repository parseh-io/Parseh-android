#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Accept a candidate whose retest failed only in device cells the owner waived in .github/release-waivers.json.

Every other check of acceptance-evidence.py still applies: the immutable candidate, the newest retest for
these inputs, an unchanged test harness, the artifact verification job and every cell that is not waived.
"""
import argparse
import importlib.util
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlencode

spec = importlib.util.spec_from_file_location("evidence", Path(__file__).with_name("acceptance-evidence.py"))
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)
require, green = evidence.require, evidence.green
WAIVERS = Path(__file__).resolve().parents[1] / "release-waivers.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("candidate_run")
    parser.add_argument("unsigned_sha256")
    parser.add_argument("--retest-run", required=True)
    args = parser.parse_args()

    waiver = json.loads(WAIVERS.read_text()).get(args.tag)
    require(waiver is not None, "No waiver is recorded for " + args.tag)
    require(waiver["candidate_run"] == args.candidate_run and waiver["unsigned_sha256"] == args.unsigned_sha256
            and waiver["retest_run"] == args.retest_run, "The waiver names a different candidate or retest")
    waived = set(waiver["cells"])
    require(waived and waived < evidence.CELLS, "A waiver must name some, but not all, device cells")
    require(waiver.get("fix_in") and waiver.get("reason"), "A waiver must record its reason and fix version")

    run, _, _, _ = evidence.candidate(args.tag, args.candidate_run, args.unsigned_sha256)
    require(run["status"] == "completed", "Wait for the original tag run to finish")
    if env := os.environ.get("GITHUB_ENV"):
        with Path(env).open("a") as output:
            print("CANDIDATE_COMMIT=" + run["head_sha"], file=output)

    default_branch = os.environ["DEFAULT_BRANCH"]
    retest = evidence.workflow_run(args.retest_run, "retest.yml", "workflow_dispatch", default_branch)
    require(retest["status"] == "completed", "Wait for the retest to finish")
    title = f"Retest {args.tag} from {args.candidate_run} ({args.unsigned_sha256})"
    require(retest["display_title"] == title, "Retest was dispatched for different inputs")
    query = urlencode({"event": "workflow_dispatch", "branch": default_branch, "created": ">=" + retest["created_at"]})
    for other in evidence.items("actions/workflows/retest.yml/runs?" + query, "workflow_runs"):
        require(other["run_number"] <= retest["run_number"] or other["display_title"] != title,
                "A newer retest exists for this candidate; require its results")
    harness = retest["head_sha"]
    subprocess.run(["git", "merge-base", "--is-ancestor", harness, os.environ["GITHUB_SHA"]], check=True)
    subprocess.run(["git", "diff", "--exit-code", "--quiet", harness, os.environ["GITHUB_SHA"], "--",
                    *evidence.TEST_FILES], check=True)

    attempt = retest["run_attempt"]
    tested = evidence.jobs(f"actions/runs/{args.retest_run}/attempts/{attempt}/jobs")
    require(green(tested.get("Verify existing candidate artifacts", {})), "The retest did not verify the candidate")
    for name in evidence.CELLS:
        row = tested.get("Devices / " + name, {})
        require(row.get("run_attempt") == attempt and row.get("status") == "completed", "Device job missing: " + name)
        if name in waived:
            require(row.get("conclusion") in ("success", "failure"), "Waived device job did not run: " + name)
        else:
            require(row.get("conclusion") == "success", "Device job not waived and did not pass: " + name)
    print(f"Accepted {args.tag} with waived cells {sorted(waived)}; fix in {waiver['fix_in']}")


if __name__ == "__main__":
    main()
