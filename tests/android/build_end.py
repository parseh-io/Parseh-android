# SPDX-License-Identifier: GPL-3.0-or-later
"""A build does not outlive the engine that asked for it. A long book is added; while its reader is being built in
":build", the engine is killed as Android kills it (SIGKILL: none of the app's code runs). The build must end with it,
and the next engine makes the reader. The same after an edit, whose reader is then behind its own text (Parseh a0.8.9).
Until build 13 the build went on by itself, beside the one the next start began."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from acceptance import APP, until
from bridge_acceptance import tap

BOOK = "no_backup/parseh/books/persian/long-fa"
CHAPTERS = 150


def inside(target, *command):
    return target.adb("shell", "run-as", APP, *command, check=False)


def pid(target, process):
    return target.adb("shell", "pidof", APP + ":" + process, check=False)


def alive(target, number):
    """Is this very process still running? A name could be a new process's, and a killed one waiting to be reaped is Z."""
    stat = target.adb("shell", "cat", "/proc/%s/stat" % number, check=False)
    return ":build" in stat and stat.rpartition(")")[2].split()[0] != "Z"


def worked(target, number):
    """The processor time a process has used, in ticks (a hundredth of a second)."""
    fields = target.adb("shell", "cat", "/proc/%s/stat" % number, check=False).rpartition(")")[2].split()
    return int(fields[11]) + int(fields[12]) if len(fields) > 12 else 0


def reader(target):
    return "index.html" in inside(target, "ls", BOOK + "/reader")


def now(target):
    """The build process there is, if any, and what it has worked so far."""
    build = pid(target, "build")
    return build, worked(target, build) if build else 0


def cut(target, before):
    """Once the build has worked for a second since `before`, the engine is killed; the build must be gone within ten."""
    def under_way():
        build, ticks = now(target)
        return build if ticks - (before[1] if build == before[0] else 0) > 100 else None
    build = until("the reader's build under way", under_way, 90)
    inside(target, "kill", "-9", pid(target, "engine"))
    try:
        until("the build to end with its engine", lambda: not alive(target, build), 10)
    except AssertionError:
        raise AssertionError("the build went on after its engine was killed, for 10 s and more") from None


def run(target, page, stack, tmp, checkout):
    out = tmp / "long-book"
    out.mkdir()
    subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("long_persian_book.py")), str(checkout), str(out),
                    str(CHAPTERS)], check=True, stdout=subprocess.PIPE, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    name = uuid.uuid4().hex[:6] + "-long.zip"
    target.adb("push", str(out / "long-fa.zip"), "/sdcard/Download/" + name)
    target.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
               "-d", "file:///sdcard/Download/" + name)
    stack.callback(target.adb, "shell", "rm", "-f", "/sdcard/Download/" + name, check=False)

    def click(selector):
        js = "document.querySelector(" + json.dumps(selector) + ")"
        until(selector, lambda: page.js(f"!!{js} && !{js}.disabled && {js}.getClientRects().length > 0"))
        page.js(f"{js}.click(); true")

    page.goto("/m/books/add/")
    click("#choose")
    tap(target, name)
    until("archive examined", lambda: page.js("!!document.querySelector('#facts')?.textContent.trim()"))
    before = now(target)
    click("#flow [data-dk=next]")
    # The book is in its place, its reader is owed, and the build has worked for a second since.
    until("the book in its place, its reader owed", lambda: ".reader-tried.json" in inside(target, "ls", "-a", BOOK), 90)
    cut(target, before)
    assert not reader(target), "the build ended by finishing, not with its engine"
    print("PASS: a reader's build ended with the engine that Android killed", flush=True)
    target.open()
    until("the reader, made by the next engine", lambda: reader(target)
          and ".reader-tried.json" not in inside(target, "ls", "-a", BOOK), 300)
    page = target.page(stack)
    page.goto("/books/persian/long-fa/reader/")
    page.assert_mobile()
    print("PASS: the next engine built the reader again, and it opens", flush=True)

    title = "Edited-" + uuid.uuid4().hex[:6]
    before = now(target)
    page.js("fetch('/books/persian/long-fa/reader/__edit/meta', {method: 'POST', headers: {'Content-Type': 'application/json'}, "
            "body: " + json.dumps(json.dumps({"fields": {"title_en": title}})) + "}).catch(() => 0); true")
    until("the edit kept", lambda: title in inside(target, "cat", BOOK + "/book.json"))
    cut(target, before)
    shown = lambda: int(inside(target, "grep", "-c", title, BOOK + "/reader/index.html") or 0)      # noqa: E731
    assert not shown(), "the reader was made before the engine could be killed: a longer book is needed"
    target.open()
    until("the edited book's reader, made by the next engine", lambda: shown()
          and ".reader-tried.json" not in inside(target, "ls", "-a", BOOK), 400)
    print("PASS: a reader whose build was cut after an edit is made again at the next start", flush=True)
    return target.page(stack)
