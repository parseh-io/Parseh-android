# SPDX-License-Identifier: GPL-3.0-or-later
"""Every piece of background work in a notification with its progress (build 4, A5).

A sync with a computer, a job sent to that computer, and a long book built on this device run at the same time.
While they run, each record of Parseh's /__work must have a card: the first on the ongoing card, each other on
a card of its own, with a bar that counts when the record has a total and an indeterminate bar otherwise. When
the work ends, no work card is left."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from acceptance import APP, pair_partner, start_partner, until
from bridge_acceptance import tap
from locked_sync import Computer, MIB

# The ongoing card's id, and the id of each further record's card (EngineWork.NOTIFICATION, EngineWork.MORE).
MAIN, MORE = "2", "4"


def cards(target):
    """Parseh's work cards as Android holds them: key -> (title, text, progress, max, indeterminate)."""
    out = {}
    for key in target.adb("shell", "cmd", "notification", "list").splitlines():
        parts = key.split("|")
        if len(parts) < 4 or parts[1] != APP or parts[2] not in (MAIN, MORE):
            continue
        dump = target.adb("shell", "cmd", "notification", "get", shlex.quote(key), check=False)
        def extra(name):
            found = re.search(r"android\." + name + r"=(?:\w+ )?\((.*)\)\s*$", dump, re.MULTILINE)
            return found[1] if found else None
        title = extra("title")
        # A card read while Android replaces it has no title yet; "Parseh is ready" is not work.
        if title is None or title == "Parseh is ready":
            continue
        out[key] = (title, extra("text"), extra("progress"), extra("progressMax"),
                    extra("progressIndeterminate") == "true")
    return out


def import_book(target, page, bundle):
    dest = "/sdcard/Download/" + bundle.name
    target.adb("push", str(bundle), dest)
    target.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", "file://" + dest)

    def click(selector):
        js = "document.querySelector(" + json.dumps(selector) + ")"
        until(selector, lambda: page.js(f"!!{js} && !{js}.disabled && {js}.getClientRects().length > 0"))
        page.js(f"{js}.click(); true")
    page.goto("/m/books/add/")
    click("#choose")
    tap(target, bundle.name)
    until("the book's facts", lambda: page.js("!!document.querySelector('#facts')?.textContent.trim()"), 60)
    click("#flow [data-dk=next]")


def run(target, page, stack, apk, root, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    bundle_dir = root / "long-book"
    subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("long_persian_book.py")), str(checkout),
                    str(bundle_dir), "300"], check=True, cwd=root, stdout=subprocess.DEVNULL)
    bundle = bundle_dir / "long-fa.zip"
    host = Computer(root)
    port, computer = start_partner(stack, apk, root, host.prepare,
                                   Path(__file__).with_name("paced_computer.py").resolve())
    page.api("/m/holds/api/light", {"kinds": {"book": False, "video": False}})
    for i in range(6):
        host.seed("film", "work-film-%02d" % i, 8 * MIB, 3.0)
    peer = pair_partner(target, page, stack, port, computer)
    page.api("/settings/api/devices/switches", {"send": True})
    computer("/settings/api/devices/switches", {"accept": True})
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    # Twelve drawings: long enough for the computer to say "drawing 3 of 12" while the device follows it.
    drawings = "".join("::::latex\n\\fbox{Android %d: $x^%d+y^2=1$}\n::::\n\n" % (n, n) for n in range(12))
    job = page.api("/__jobs/draw", dict(markdown=drawings, send_to=peer,
                                        title="A drawing for the cards", job_meta=dict(link="/m/settings/jobs/")))
    import_book(target, page, bundle)

    seen_records, seen_cards, together = {}, {}, 0
    started = time.time()
    idle_since = None
    while time.time() - started < 240:
        work = page.api("/__work")
        records = work.get("work") or []
        shown = cards(target)
        for r in records:
            kind = "here" if r.get("phase") == "here" else r.get("what")
            seen_records.setdefault(kind, r)
        for title, text, progress, most, spinning in shown.values():
            seen_cards.setdefault(title, (text, progress, most, spinning))
        if len(records) >= 2 and len(shown) >= len(records):
            together = max(together, len(shown))
        if not work.get("busy"):
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 8:
                break
        else:
            idle_since = None
        time.sleep(.5)
    print("records seen:", json.dumps({k: {f: v.get(f) for f in ("title", "stage", "done", "total", "bytes_total")}
                                       for k, v in seen_records.items()}, ensure_ascii=False), flush=True)
    print("cards seen:", json.dumps(seen_cards, ensure_ascii=False), flush=True)
    assert "here" in seen_records, "no work on this device appeared in /__work: " + json.dumps(seen_records)[:400]
    here = seen_records["here"]
    title = here.get("title") or "Parseh is working on this device"
    assert title in seen_cards, "no card for the work on this device (%s): %s" % (title, list(seen_cards))
    text, progress, most, spinning = seen_cards[title]
    assert spinning or (most and most != "0"), "the work on this device had no bar: %r" % (seen_cards[title],)
    assert any(t and t.startswith("Parseh is syncing with ") for t in seen_cards), "no sync card: %s" % list(seen_cards)
    assert together >= 2, "two records of /__work were never on two cards at once"
    print("PASS: work on this device had its own card (%s), with %s bar"
          % (title, "an indeterminate" if spinning else "a counted"), flush=True)
    if "job" in seen_records:
        job_cards = [t for t in seen_cards if t and (t.startswith("Following work on ") or t.startswith("Sending work to "))]
        assert job_cards, "the job sent to the computer had no card: %s" % list(seen_cards)
        print("PASS: the job sent to the computer had its card: %s, %r" % (job_cards[0], seen_cards[job_cards[0]][0]),
              flush=True)
    else:
        # UNCHECKED, not PASS: the release check's record lists it with the cells where the job ended first.
        print("UNCHECKED: the card of the job sent to the computer (the job ended before /__work showed it)", flush=True)
        print("the job that ended first: %s" % job.get("job", {}).get("id"), flush=True)
    until("no work card left once the work ended", lambda: not cards(target), 60)
    print("PASS: every work card was gone when the work ended", flush=True)
