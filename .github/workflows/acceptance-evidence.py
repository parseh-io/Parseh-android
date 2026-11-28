#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify immutable candidate artifacts and check GitHub's device-job conclusions."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlencode

CELLS = {f"Installed app on {device} ({orientation})" for device in ("pixel_7", "pixel_tablet")
         for orientation in ("upright", "sideways")}
BUILD_JOBS = {"Build app (primary)", "Build app (comparison)", "Compare unsigned release builds",
              "Prepare tagged draft for owner signing"}
ARTIFACTS = {"acceptance-apks", "unsigned-primary", "unsigned-comparison"}
TEST_FILES = [".github/workflows/retest.yml", ".github/workflows/device-acceptance.yml",
              ".github/workflows/release-smoke.sh", ".github/workflows/run-acceptance.sh",
              ".github/workflows/acceptance-evidence.py", "tests/android"]


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def api(path):
    repo = os.environ["GITHUB_REPOSITORY"]
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/{path}"]))


def items(path, field):
    separator = "&" if "?" in path else "?"
    page = 1
    while True:
        batch = api(f"{path}{separator}per_page=100&page={page}")[field]
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def jobs(path):
    # Partial GitHub reruns retain successful jobs from preceding attempts.
    return {row["name"]: row for row in sorted(items(path, "jobs"), key=lambda r: (r["run_attempt"], r["id"]))}


def green(job):
    return job.get("status") == "completed" and job.get("conclusion") == "success"


def check_cells(rows, legacy=False, attempt=None):
    for name in CELLS:
        names = ["Devices / " + name] + ([name] if legacy else [])
        matches = [rows[k] for k in names if k in rows]
        require(len(matches) == 1 and green(matches[0]) and (attempt is None or matches[0]["run_attempt"] == attempt),
                "Missing successful emulator job: " + name)


def workflow_run(run_id, filename, event, branch):
    require(re.fullmatch(r"[1-9][0-9]*", run_id), "Invalid workflow run ID")
    run = api("actions/runs/" + run_id)
    workflow = api("actions/workflows/" + filename)
    repo = os.environ["GITHUB_REPOSITORY"].lower()
    require(run["workflow_id"] == workflow["id"] and run["path"] == ".github/workflows/" + filename
            and run["event"] == event and run["head_branch"] == branch
            and run["repository"]["full_name"].lower() == repo and run["head_repository"]["full_name"].lower() == repo,
            f"Run {run_id} is not {filename} for {branch} in this repository")
    return run


def candidate(tag, run_id, digest):
    require(re.fullmatch(r"android-[A-Za-z0-9._-]+-[1-9][0-9]*", tag), "Invalid Android tag")
    require(re.fullmatch(r"[0-9a-f]{64}", digest), "Invalid unsigned APK digest")
    ref = api("git/ref/tags/" + tag)["object"]
    while ref["type"] == "tag":
        ref = api("git/tags/" + ref["sha"])["object"]
    run = workflow_run(run_id, "app.yml", "push", tag)
    require(ref["type"] == "commit" and run["head_sha"] == ref["sha"], "The tag moved since this build")
    rows = jobs(f"actions/runs/{run_id}/jobs?filter=all")
    for name in BUILD_JOBS:
        require(green(rows.get(name, {})), "Missing successful candidate job: " + name)
    for name, row in rows.items():
        if name.removeprefix("Devices / ") not in CELLS:
            require(green(row), "Candidate job did not pass: " + name)
    artifacts = {}
    for item in items(f"actions/runs/{run_id}/artifacts", "artifacts"):
        name = item["name"]
        if name in ARTIFACTS:
            require(not item["expired"] and name not in artifacts and re.fullmatch(r"sha256:[0-9a-f]{64}", item["digest"]),
                    "Candidate artifact expired, ambiguous or missing digest: " + name)
            artifacts[name] = {"id": item["id"], "digest": item["digest"]}
    require(artifacts.keys() == ARTIFACTS, "A candidate APK artifact is missing")
    identity = {"repository": run["repository"]["id"], "tag": tag, "commit": ref["sha"],
                "run": int(run_id), "attempt": run["run_attempt"], "unsigned_sha256": digest, "artifacts": artifacts}
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    print(json.dumps(identity, sort_keys=True))
    return run, rows, artifacts, fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("identify", "verify"))
    parser.add_argument("tag")
    parser.add_argument("candidate_run")
    parser.add_argument("unsigned_sha256")
    parser.add_argument("--retest-run", default="")
    args = parser.parse_args()
    run, rows, artifacts, fingerprint = candidate(args.tag, args.candidate_run, args.unsigned_sha256)
    if args.operation == "identify":
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as outputs:
            for key, name in (("debug_id", "acceptance-apks"), ("unsigned_id", "unsigned-primary"),
                              ("comparison_id", "unsigned-comparison")):
                print(f"{key}={artifacts[name]['id']}", file=outputs)
            print("fingerprint=" + fingerprint, file=outputs)
        return
    require(run["status"] == "completed", "Wait for the original tag run to finish")
    if env := os.environ.get("GITHUB_ENV"):
        with Path(env).open("a") as output:
            print("CANDIDATE_COMMIT=" + run["head_sha"], file=output)
    if not args.retest_run:
        require(run["conclusion"] == "success", "The tag run failed; supply a successful candidate retest run")
        check_cells(rows, legacy=True)
        return

    default_branch = os.environ["DEFAULT_BRANCH"]
    evidence = workflow_run(args.retest_run, "retest.yml", "workflow_dispatch", default_branch)
    require(evidence["status"] == "completed" and evidence["conclusion"] == "success", "Retest has not passed")
    title = f"Retest {args.tag} from {args.candidate_run} ({args.unsigned_sha256})"
    require(evidence["display_title"] == title, "Retest was dispatched for different inputs")
    query = urlencode({"event": "workflow_dispatch", "branch": default_branch, "created": ">=" + evidence["created_at"]})
    for other in items("actions/workflows/retest.yml/runs?" + query, "workflow_runs"):
        require(other["run_number"] <= evidence["run_number"] or other["display_title"] != title,
                "A newer retest exists for this candidate; require its results")
    harness_sha = evidence["head_sha"]
    subprocess.run(["git", "merge-base", "--is-ancestor", harness_sha, os.environ["GITHUB_SHA"]], check=True)
    subprocess.run(["git", "diff", "--exit-code", "--quiet", harness_sha, os.environ["GITHUB_SHA"], "--", *TEST_FILES],
                   check=True)
    # GitHub records the fingerprint in the final job name after all four emulators pass.
    attempt = evidence["run_attempt"]
    tested = jobs(f"actions/runs/{args.retest_run}/attempts/{attempt}/jobs")
    check_cells(tested, attempt=attempt)
    receipt = tested.get("Accepted candidate " + fingerprint, {})
    require(green(receipt) and receipt["run_attempt"] == attempt, "Retest belongs to another candidate or attempt")


if __name__ == "__main__":
    main()
