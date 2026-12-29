#!/usr/bin/env python3
"""What the one-command release check runs, and why: the default set or every cell, and Parseh's pages or not.

    release_scope.py decide OUT --root REPO --commit SHA --prev-tag TAG --new-apk APK [--prev-apk APK]
                            [--all-cells] [--with-pages]

writes OUT/scope.json and prints one line per device unit to run, "<cell>/<suite>" or "release-smoke"/"upgrade".

- **The default set**, on one emulator (phone upright): the release smoke, the upgrade cell from the previous build,
  and the app's own seams (DEFAULT_SUITES).
- **Every cell** (the four cells as before, phone and tablet, upright and sideways, with the long suites) when the
  app's own code changed since the previous tag (app/src, app/build.gradle.kts beyond the build number,
  tests/sender), when --all-cells asks, or when there is no previous tag to compare with.
- **Parseh's pages inside the app** (tests/android/pages.json) when the two payload manifests differ in a page file,
  when there is no previous payload to compare with, or when --with-pages asks. Otherwise Parseh's own
  tests/app_*.mjs hold those pages. The work cards (work-cards) are among them: Parseh's job files bring them back.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import fnmatch
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# The app's own seams, in the order they run on the phone upright (tools/acceptance/run-units.sh):
# locked sync without the hourly worker, the boot case, the whole suite (shell, shares, bridge, imports, one
# pairing and sync, the platform doors, rotation, split screen and process death), answers, and the sync pages.
# site-view (a0.8.7): the Dehkhoda view on its debug-only stand-in; about 4 minutes, 90 s of it the give-up cell.
# reading-device (from build 13): a book's cloud, a video, the Dictionary door, the Texts shelf, the app's translator and
# the network off and on, in every release whatever changed: docs/phone-check.md leans on it.
DEFAULT_SUITES = ("locked-sync", "locked-sync-boot", "suite", "answers", "sync-device", "site-view", "reading-device")
DEFAULT_UNITS = ("release-smoke", "upgrade") + DEFAULT_SUITES
# What every cell adds, as before a0.8.7 (the four cells' suites of tools/acceptance/run-cell.sh).
LONG_SUITES = ("locked-sync-hourly", "stays-alive", "responsive", "work-cards")
APP_PATHS = ("app/src", "app/build.gradle.kts", "tests/sender")
BUILD_NUMBER = re.compile(r"^[-+]\s*val buildNumber = \d+\s*$")


def manifest(apk):
    """The files map of the Parseh payload inside an APK: path (without the parseh-<version>/ folder) -> entry."""
    with zipfile.ZipFile(apk) as outer, outer.open("assets/parseh.zip") as stream:
        with zipfile.ZipFile(io.BytesIO(stream.read())) as payload:
            name, = [n for n in payload.namelist() if re.fullmatch(r"parseh-[^/]+/\.parseh-release\.json", n)]
            return json.loads(payload.read(name))["files"]


def changed(before, after):
    """Paths added, removed, or with another SHA-256."""
    paths = set(before) | set(after)
    return sorted(p for p in paths if (before.get(p) or {}).get("sha256") != (after.get(p) or {}).get("sha256"))


def page_suites(changes, rules, forced=False):
    """The suites of Parseh's pages to run, the page files that brought each back, and the reason in words."""
    suites = rules["suites"]
    if forced:
        return {"changed": changes or [], "suites_run": sorted(suites), "matched": {},
                "reason": "--with-pages asked for every suite of Parseh's pages"}
    if changes is None:
        return {"changed": None, "suites_run": sorted(suites), "matched": {},
                "reason": "no previous payload to compare with: every suite of Parseh's pages runs"}
    def hits(globs):
        return sorted(p for p in changes if any(fnmatch.fnmatchcase(p, g) for g in globs))
    shared = hits(rules.get("shared", []))
    matched = {suite: sorted(set(shared + hits(globs))) for suite, globs in suites.items()}
    matched = {suite: files for suite, files in matched.items() if files}
    if not matched:
        return {"changed": changes, "suites_run": [], "matched": {},
                "reason": f"no page file among the payload's {len(changes)} changed file(s): Parseh's own suites "
                          "hold its pages"}
    some = sorted({f for files in matched.values() for f in files})
    return {"changed": changes, "suites_run": sorted(matched), "matched": matched,
            "reason": f"{len(some)} page file(s) changed ({', '.join(some[:6])}{' …' if len(some) > 6 else ''})"}


def app_changes(names, gradle_patch):
    """The app's own files changed, leaving out a build file whose only change is the build number."""
    out = []
    for name in names:
        if name == "app/build.gradle.kts":
            lines = [l for l in gradle_patch.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---"))]
            if lines and all(BUILD_NUMBER.match(l) for l in lines):
                continue
        out.append(name)
    return out


def cells(changes, forced):
    if forced:
        return {"set": "all-cells", "reason": "--all-cells asked for the four cells"}
    if changes is None:
        return {"set": "all-cells", "reason": "no previous tag to compare the app's code with"}
    if changes:
        shown = ", ".join(changes[:6]) + (" …" if len(changes) > 6 else "")
        return {"set": "all-cells", "reason": f"the app's own code changed since the previous tag: {shown}"}
    return {"set": "default", "reason": "the app's own code is the previous tag's (beyond the build number)"}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def units(decision):
    """The device units in the order they run: "<cell>/<suite>", or the two of the phone's emulator."""
    pages = decision["pages"]["suites_run"]
    head = ["release-smoke", "upgrade"] if decision["upgrade"]["from"] else ["release-smoke"]
    if decision["cells"]["set"] == "default":
        return head + [f"phone-upright/{s}" for s in DEFAULT_SUITES + tuple(pages)]
    out = list(head)
    for cell in ("phone-upright", "phone-sideways", "tablet-upright", "tablet-sideways"):
        # work-cards is a long suite and one the payload's job files bring back: once a cell
        suites = DEFAULT_SUITES + LONG_SUITES + tuple(s for s in pages if s not in LONG_SUITES)
        if cell == "phone-sideways":
            suites += ("export-recovery",)   # refused notifications, as the four cells did
        out += [f"{cell}/{s}" for s in suites]
    return out


def decide(out, root, commit, prev_tag, new_apk, prev_apk=None, all_cells=False, with_pages=False):
    rules = json.loads((root / "tests/android/pages.json").read_text())
    if prev_tag:
        names = git(root, "diff", "--name-only", f"{prev_tag}^{{commit}}", commit, "--", *APP_PATHS).split()
        patch = git(root, "diff", "-U0", f"{prev_tag}^{{commit}}", commit, "--", "app/build.gradle.kts")
        app = app_changes(names, patch)
    else:
        app = None
    changes = changed(manifest(prev_apk), manifest(new_apk)) if prev_apk else None
    decision = {"prev_tag": prev_tag, "cells": cells(app, all_cells), "app_changes": app,
                "pages": page_suites(changes, rules, with_pages),
                "upgrade": {"from": prev_tag if prev_apk else None,
                            "reason": None if prev_apk else "no previous build is kept or published to update from"}}
    decision["units"] = units(decision)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "scope.json").write_text(json.dumps(decision, indent=2, ensure_ascii=False) + "\n")
    return decision


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("decide")
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--commit", required=True)
    p.add_argument("--prev-tag", default="")
    p.add_argument("--new-apk", type=Path, required=True)
    p.add_argument("--prev-apk", type=Path)
    p.add_argument("--all-cells", action="store_true")
    p.add_argument("--with-pages", action="store_true")
    args = parser.parse_args(argv)
    decision = decide(args.out, args.root, args.commit, args.prev_tag or None, args.new_apk, args.prev_apk,
                      args.all_cells, args.with_pages)
    print("\n".join(decision["units"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
