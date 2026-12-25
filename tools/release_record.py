#!/usr/bin/env python3
"""The release check's record: every attempt, its cells and their reds, and what the signing gate may sign.

    release_record.py begin  OUT --mode full|retry|host-only --commit SHA [--cause TEXT] [--scope SCOPE.json]
    release_record.py cell   OUT NAME pass|fail LOG [--expected N]
    release_record.py plan   OUT --scope SCOPE.json
    release_record.py pending OUT
    release_record.py result OUT NAME
    release_record.py finish OUT --variant V --payload SHA --tag TAG --commit SHA --unsigned SHA --debug SHA
    release_record.py verify RECORD --commit SHA --sha SHA [--accept-host-only]
    release_record.py junit  FOLDER

An attempt lives in OUT/attempts/<n>/: attempt.json, and one <cell>.json per cell it ran (the two lanes write apart,
so they never race). record.json is written only when the build may be signed: result "pass" once the four cells
have passed, or "host-only" when no device ran. A retry needs the cause of the red it reruns, and there is at most
one. A line "UNCHECKED: <what>" in a cell's log is a subject the suite did not reach: it is not a PASS, and the record
lists it with the cells that printed it.

From a0.8.7 an attempt carries the plan it was begun with (the units of tools/release_scope.py's scope.json: the
default set on one emulator, "release-smoke", "upgrade" and "phone-upright/<suite>", or every cell's suites), and
result "pass" needs every planned unit passed. A unit held to a PASS floor (--expected) that printed fewer PASS
lines is red, whatever its exit. An attempt begun without a plan is the four cells, as before a0.8.7.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

CELLS = ("phone-upright", "phone-sideways", "tablet-upright", "tablet-sideways")
MODES = ("full", "retry", "host-only", "resume")
APP = "io.parseh.app"
ANR = re.compile(r"\bANR in ([a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+)+(?::[A-Za-z0-9_.]+)?)")
UNIT = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)?$")
RED = re.compile(r"^(FAIL: .*|[A-Za-z_.]*(Error|Exception|ExceptionGroup)\b.*|.*Timed out waiting for .*)$")


class RecordError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def attempts(out):
    """Every attempt so far, oldest first, each with the cells it ran."""
    found = []
    for folder in sorted((Path(out) / "attempts").glob("*"), key=lambda p: int(p.name) if p.name.isdigit() else -1):
        if not folder.name.isdigit() or not (folder / "attempt.json").is_file():
            continue
        attempt = json.loads((folder / "attempt.json").read_text())
        attempt["cells"] = {p.stem.replace("__", "/"): json.loads(p.read_text())
                            for p in sorted(folder.glob("*.json")) if p.name != "attempt.json"}
        found.append(attempt)
    return found


def plan_of(history):
    """The units the first attempt planned (the four cells for an attempt begun without a plan)."""
    return list(history[0].get("plan") or CELLS) if history else list(CELLS)


def pending(out):
    """The planned units whose latest result is not a pass, in the plan's order."""
    history = attempts(out)
    latest = {}
    for attempt in history:
        latest.update({name: entry["result"] for name, entry in attempt["cells"].items()})
    return [name for name in plan_of(history) if latest.get(name) != "pass"]


def plan(out, scope):
    """Give the check's first attempt the units of scope.json, once the build said what runs."""
    history = attempts(out)
    if len(history) != 1 or history[0]["mode"] != "full" or history[0].get("plan"):
        raise RecordError("Only a full check's first attempt is planned, once.")
    bad = [u for u in scope["units"] if not UNIT.match(u)]
    if bad or not scope["units"]:
        raise RecordError("Unknown or no unit names: " + ", ".join(bad))
    path = Path(out) / "attempts" / str(history[0]["n"]) / "attempt.json"
    attempt = json.loads(path.read_text())
    attempt.update(plan=list(scope["units"]), scope=scope)
    path.write_text(json.dumps(attempt, indent=2, ensure_ascii=False) + "\n")


def latest_entry(out, name):
    for attempt in reversed(attempts(out)):
        if name in attempt["cells"]:
            return attempt["cells"][name]
    return None


def latest_result(out, name):
    for attempt in reversed(attempts(out)):
        if name in attempt["cells"]:
            return attempt["cells"][name]["result"]
    return None


def begin(out, mode, commit, cause=None, plan=None, scope=None):
    if mode not in MODES:
        raise RecordError("Unknown mode " + mode)
    before = attempts(out)
    if mode == "retry":
        if not (cause or "").strip():
            raise RecordError("A retry needs the cause of the red it reruns (--cause).")
        if not any(a["mode"] == "full" and a["commit"] == commit for a in before):
            raise RecordError("Nothing to retry: no full attempt of " + commit + " is recorded here.")
        if any(a["mode"] == "retry" for a in before):
            raise RecordError("This check has had its one retry. Find the cause, mend it and run the check again.")
    elif mode == "resume":
        # The device tier was refused because the computer was busy: it runs now, and that is not the one retry.
        if not before or not before[-1].get("busy"):
            raise RecordError("Nothing to resume: the last attempt was not stopped because the computer was busy.")
    elif before:
        raise RecordError("A full or host-only check starts from an empty folder.")
    n = len(before) + 1
    folder = Path(out) / "attempts" / str(n)
    folder.mkdir(parents=True)
    attempt = {"n": n, "mode": mode, "commit": commit, "started": now()}
    if plan:
        bad = [u for u in plan if not UNIT.match(u)]
        if bad:
            raise RecordError("Unknown unit names: " + ", ".join(bad))
        attempt["plan"] = list(plan)
    if scope:
        attempt["scope"] = scope
    if mode == "retry":
        attempt["cause"] = cause.strip()
    (folder / "attempt.json").write_text(json.dumps(attempt, indent=2) + "\n")
    return n


def system_anrs(lines):
    """The other apps Android said were not responding (ANR), from a device log: the emulator starved, not the app."""
    found = {m.group(1) for line in lines for m in [ANR.search(line)] if m}
    return sorted(p for p in found if p.split(":")[0] != APP)


def busy(out, load, limit, **finished):
    """The device tier was not run: the computer was busy. Never a red, never a pass, and not signable."""
    history = attempts(out)
    if not history:
        raise RecordError("No attempt was begun.")
    path = Path(out) / "attempts" / str(history[-1]["n"]) / "attempt.json"
    attempt = json.loads(path.read_text())
    attempt["busy"] = {"load": load, "limit": limit, "at": now()}
    path.write_text(json.dumps(attempt, indent=2, ensure_ascii=False) + "\n")
    record = {"variant": finished["variant"], "payload_sha256": finished["payload"], "tag": finished["tag"],
              "commit": finished["commit"], "unsigned_sha256": finished["unsigned"], "debug_sha256": finished["debug"],
              "finished": now(), "result": "not run",
              "device_cells": f"not run: the computer was busy (load {load:g}, limit {limit:g})",
              "attempts": attempts(out)}
    (Path(out) / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


def cell(out, name, result, log, expected=None, device_log=None):
    if not UNIT.match(name) or result not in ("pass", "fail"):
        raise RecordError(f"Unknown cell result {name} {result}")
    current = attempts(out)
    if not current:
        raise RecordError("No attempt was begun.")
    lines = Path(log).read_text(errors="replace").splitlines() if Path(log).is_file() else []
    entry = {"result": result, "finished": now(),
             "passes": sum(line.startswith("PASS: ") for line in lines),
             "unchecked": [line[len("UNCHECKED: "):].strip() for line in lines if line.startswith("UNCHECKED: ")]}
    if device_log and Path(device_log).is_file():
        others = system_anrs(Path(device_log).read_text(errors="replace").splitlines())
        if others:
            entry["environment"] = others
    if result == "pass" and expected and entry["passes"] < expected:
        entry["result"] = result = "fail"
        entry["red"] = [f"{entry['passes']} PASS line(s) of the {expected} expected: the unit stopped early or "
                        "did not run what it checks"]
    elif result == "fail":
        # The error lines themselves, not the traceback's quoted source ("raise AssertionError(...)").
        entry["red"] = [line.strip()[:400] for line in lines
                        if RED.match(line.strip()) and not line.startswith((" ", "\t"))][:12] or \
            (["(no error line in the log)"] if lines else ["(no log)"])
    folder = Path(out) / "attempts" / str(current[-1]["n"])
    (folder / (name.replace("/", "__") + ".json")).write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")


def finish(out, variant, payload, tag, commit, unsigned, debug):
    history = attempts(out)
    if not history:
        raise RecordError("No attempt was begun.")
    record = {"variant": variant, "payload_sha256": payload, "tag": tag, "commit": commit,
              "unsigned_sha256": unsigned, "debug_sha256": debug, "finished": now()}
    if history[-1]["mode"] == "host-only":
        record.update(device_cells="not run", result="host-only")
    else:
        red = pending(out)
        if red:
            entries = {name: latest_entry(out, name) or {} for name in red}
            theirs = [f"{n} (ANR in {', '.join(e['environment'])})" for n, e in entries.items() if e.get("environment")]
            ours = [n for n, e in entries.items() if not e.get("environment")]
            said = []
            if theirs:
                said.append("red, the environment's: " + "; ".join(theirs))
            if ours:
                said.append("red, the app's or the check's: " + ", ".join(ours))
            raise RecordError("Not every cell passed. " + ". ".join(said))
        record.update(device_cells="passed", result="pass")
        scope = history[0].get("scope")
        if history[0].get("plan"):
            record.update(set=(scope or {}).get("cells", {}).get("set", "planned"), scope=scope,
                          units=plan_of(history))
    unchecked = {}
    for name in plan_of(history):
        for attempt in reversed(history):
            if name in attempt["cells"]:
                for what in attempt["cells"][name]["unchecked"]:
                    unchecked.setdefault(what, []).append(name)
                break
    record.update(retries=sum(a["mode"] == "retry" for a in history), attempts=history, unchecked=unchecked)
    (Path(out) / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


def verify(path, commit, sha, accept_host_only=False):
    """What the signing gate may sign, said in words; RecordError when it may not."""
    path = Path(path)
    if not path.is_file():
        raise RecordError(f"No record at {path}: run tools/release-check.sh first.")
    record = json.loads(path.read_text())
    if record.get("commit") != commit or record.get("unsigned_sha256") != sha:
        raise RecordError(f"The record is of another build: commit {record.get('commit')}, "
                          f"unsigned SHA-256 {record.get('unsigned_sha256')}.")
    result, cells = record.get("result"), record.get("device_cells")
    if result == "pass" and cells == "passed" and record.get("set") == "default":
        scope = record.get("scope") or {}
        pages = (scope.get("pages") or {}).get("suites_run") or []
        said = (f"the default set passed on one emulator ({', '.join(record.get('units', []))}); "
                f"why not every cell: {(scope.get('cells') or {}).get('reason', '?')}; Parseh's pages: "
                + (", ".join(pages) if pages else "not run") + f" ({(scope.get('pages') or {}).get('reason', '?')})")
        retries = [a for a in record.get("attempts", []) if a.get("mode") == "retry"]
        if retries:
            said += "; after a retry of " + ", ".join(sorted(retries[-1].get("cells", {}))) \
                    + " (cause: " + retries[-1].get("cause", "?") + ")"
    elif result == "pass" and cells == "passed":
        said = "the four device cells passed"
        retries = [a for a in record.get("attempts", []) if a.get("mode") == "retry"]
        if retries:
            said += ", after a retry of " + ", ".join(sorted(retries[-1].get("cells", {}))) \
                    + " (cause: " + retries[-1].get("cause", "?") + ")"
    elif result == "pass" and "device_cells" not in record:
        # Builds 5-10 wrote no device_cells: their record.json was written only once all four cells had passed, and
        # --host-only (build 11) did not exist yet. Their attempts were not kept.
        said = "the four device cells passed (a record from before a0.8.7: its attempts and retries were not kept)"
    elif result == "not run":
        raise RecordError(f"This record says {cells}: nothing ran on a device. Resume it when the computer is quiet "
                          "(tools/release-check.sh --resume <tag>).")
    elif result == "host-only" and cells == "not run":
        if not accept_host_only:
            raise RecordError("This record is host-only: NO device ran. Sign it only with --accept-host-only.")
        said = "host-only: NO device ran, by the owner's explicit choice"
    else:
        raise RecordError(f"The record says result {result!r} with device_cells {cells!r}: "
                          "neither a full pass nor a host-only check (a record from before a0.8.7 that called a "
                          "host-only check 'pass' must be made again).")
    if record.get("unchecked"):
        said += "; not reached by the suites: " + "; ".join(
            f"{what} ({', '.join(where)})" for what, where in record["unchecked"].items())
    return f"Signing {record.get('tag')} at {commit}, unsigned SHA-256 {sha}: {said}."


def junit(folder):
    """The JUnit reports of a Gradle test task: at least one test ran, none skipped, none failed."""
    reports = sorted(Path(folder).glob("*.xml"))
    if not reports:
        raise RecordError(f"no test report in {folder}")
    total = 0
    for report in reports:
        root = ElementTree.parse(report).getroot()
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        for suite in suites:
            cases = suite.findall("testcase")
            total += len(cases)
            if int(suite.get("skipped", 0)) or any(c.find("skipped") is not None for c in cases):
                raise RecordError(f"a test was skipped in {report.name}")
            if int(suite.get("failures", 0)) or int(suite.get("errors", 0)) or \
                    any(c.find("failure") is not None or c.find("error") is not None for c in cases):
                raise RecordError(f"a test failed in {report.name}")
    if not total:
        raise RecordError(f"no test ran ({len(reports)} report(s) in {folder})")
    return total


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("begin")
    p.add_argument("out", type=Path)
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--cause")
    p.add_argument("--scope", type=Path, help="scope.json of tools/release_scope.py: its units become the plan")
    p = sub.add_parser("pending")
    p.add_argument("out", type=Path)
    p = sub.add_parser("plan")
    p.add_argument("out", type=Path)
    p.add_argument("--scope", type=Path, required=True)
    p = sub.add_parser("result")
    p.add_argument("out", type=Path)
    p.add_argument("name")
    p = sub.add_parser("cell")
    p.add_argument("out", type=Path)
    p.add_argument("name")
    p.add_argument("result")
    p.add_argument("log", type=Path)
    p.add_argument("--expected", type=int)
    p.add_argument("--device-log", type=Path, help="the device log of the unit's time, for other apps' ANRs")
    p = sub.add_parser("busy")
    p.add_argument("out", type=Path)
    p.add_argument("--load", type=float, required=True)
    p.add_argument("--limit", type=float, required=True)
    for field in ("variant", "payload", "tag", "commit", "unsigned", "debug"):
        p.add_argument("--" + field, required=True)
    p = sub.add_parser("finish")
    p.add_argument("out", type=Path)
    for field in ("variant", "payload", "tag", "commit", "unsigned", "debug"):
        p.add_argument("--" + field, required=True)
    p = sub.add_parser("verify")
    p.add_argument("record", type=Path)
    p.add_argument("--commit", required=True)
    p.add_argument("--sha", required=True)
    p.add_argument("--accept-host-only", action="store_true")
    p = sub.add_parser("junit")
    p.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "begin":
            scope = json.loads(args.scope.read_text()) if args.scope else None
            begin(args.out, args.mode, args.commit, args.cause, scope["units"] if scope else None, scope)
        elif args.command == "plan":
            plan(args.out, json.loads(args.scope.read_text()))
        elif args.command == "result":
            print(latest_result(args.out, args.name) or "none")
        elif args.command == "pending":
            print("\n".join(pending(args.out)))
        elif args.command == "cell":
            cell(args.out, args.name, args.result, args.log, args.expected, args.device_log)
        elif args.command == "busy":
            busy(args.out, args.load, args.limit, variant=args.variant, payload=args.payload, tag=args.tag,
                 commit=args.commit, unsigned=args.unsigned, debug=args.debug)
        elif args.command == "finish":
            finish(args.out, args.variant, args.payload, args.tag, args.commit, args.unsigned, args.debug)
        elif args.command == "verify":
            print(verify(args.record, args.commit, args.sha, args.accept_host_only))
        else:
            print(f"{junit(args.folder)} tests ran, none skipped or failed")
    except RecordError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
