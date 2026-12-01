# SPDX-License-Identifier: GPL-3.0-or-later
"""How quickly Parseh answers the person: cold start by phase, and each tap, back and home while the
engine is idle, syncing a big shelf, or running an add job. Needs the debug APK (its ParsehTiming marks
and android_measure.py) and a userdebug emulator (su, for the connection table).

The measurements are kept in OUT: results.json, the engine's requests.jsonl, gil.jsonl, boot.jsonl,
samples.jsonl and dumps/ (every Python thread's stack while a request was slow)."""
import json
from pathlib import Path
import re
import time

from acceptance import APP, until

TIMING = re.compile(r"ParsehTiming: (\S+) ([\d.]+)(?: (\d+))?")
MEASURE = "no_backup/measure"


def enable(target):
    """Before Parseh's first start: the engine's measuring is on only while this file exists."""
    target.adb("shell", "run-as", APP, "mkdir", "-p", MEASURE)
    target.adb("shell", "run-as", APP, "touch", MEASURE + "/on")


def marks(target):
    rows = {}
    for line in target.adb("logcat", "-d", "-s", "ParsehTiming:I", "python.stdout:I", check=False).splitlines():
        found = TIMING.search(line)
        if found:
            rows.setdefault(found[1], []).append((float(found[2]), int(found[3]) if found[3] else None))
    return rows


def pull(target, out):
    """The engine's measurement files, from the app's private storage."""
    out.mkdir(parents=True, exist_ok=True)
    listing = target.adb("shell", "run-as", APP, "find", MEASURE, "-type", "f", check=False).split()
    for path in listing:
        name = path[len(MEASURE) + 1:]
        if name == "on":
            continue
        data = target.adb("shell", "run-as", APP, "cat", path, check=False)
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(data + "\n")


def uptime(target, then=""):
    """The device's elapsedRealtime (CLOCK_BOOTTIME) just before a command runs on it."""
    return float(target.adb("shell", "cat /proc/uptime" + ("; " + then if then else "")).split()[0])


START = "am start -n %s/.MainActivity -a android.intent.action.MAIN -c android.intent.category.LAUNCHER" % APP


def phases(rows, tap):
    def first(name):
        values = rows.get(name)
        return values[0][0] if values else None
    order = [("process", "activity-process"), ("activity", "activity-create"), ("engine process", "engine-process"),
             ("python started", "python-started"), ("models ready", "models-ready"), ("installed", "installed"),
             ("imported serve", "imported-serve"), ("listening", "listening"), ("answered", "engine-answered"),
             ("endpoint in activity", "endpoint-in-activity"), ("page load", "page-load"),
             ("page visible", "page-visible"), ("page finished", "page-finished")]
    out = {}
    for label, mark in order:
        at = first(mark)
        if at is not None:
            out[label] = round(at - tap, 3)
    return out


def cold_start(target, kind="cold"):
    """From the launcher's tap to the first page drawn. cold: nothing running. page: the engine alive,
    the page's process killed. first: a fresh install that unpacks Parseh."""
    if kind == "cold":
        target.adb("shell", "am", "force-stop", APP)
        time.sleep(2)
    elif kind == "page":
        target.adb("shell", "input", "keyevent", "KEYCODE_HOME")
        time.sleep(1)
        activity = target.adb("shell", "pidof", APP, check=False)
        target.adb("shell", "su", "0", "kill", "-9", activity, check=False)
        until("the page's process to stop", lambda: target.adb("shell", "pidof", APP, check=False) != activity)
    target.adb("logcat", "-c")
    tap = uptime(target, START)
    until("the first page drawn", lambda: "page-visible" in marks(target), 180)
    time.sleep(1)
    return {"kind": kind, "phases": phases(marks(target), tap)}


def offset(page):
    """Device epoch minus host epoch, in seconds."""
    best = None
    for _ in range(5):
        t0 = time.time()
        device = page.js("Date.now()") / 1000
        t1 = time.time()
        if best is None or t1 - t0 < best[0]:
            best = (t1 - t0, device - (t0 + t1) / 2)
    return best[1]


def connections(target):
    """Open TCP connections to the engine's port, by process and state (the WebView's pool is in the page's process)."""
    script = ("for p in $(pidof %s) $(pidof %s:engine); do echo pid $p; ls -l /proc/$p/fd 2>/dev/null | "
              "grep -o 'socket:\\[[0-9]*\\]'; done; echo tables; cat /proc/net/tcp /proc/net/tcp6") % (APP, APP)
    text = target.adb("shell", "su", "0", "sh", "-c", json.dumps(script), check=False)
    owner, pid = {}, None
    head, _, tables = text.partition("tables")
    for line in head.split():
        if line.startswith("socket:["):
            owner[line[8:-1]] = pid
        elif line != "pid":
            pid = line
    return owner, tables


def count(target, port, activity, engine):
    owner, tables = connections(target)
    states = {"01": "established", "06": "time_wait", "08": "close_wait", "04": "fin_wait1", "05": "fin_wait2",
              "02": "syn_sent", "03": "syn_recv"}
    hexport = "%04X" % port
    out = {}
    for line in tables.splitlines():
        cols = line.split()
        if len(cols) < 10 or ":" not in cols[1]:
            continue
        local, remote, state, inode = cols[1].split(":")[1], cols[2].split(":")[1], cols[3], cols[9]
        if hexport not in (local, remote):
            continue
        who = {activity: "page", engine: "engine"}.get(owner.get(inode), "other")
        side = "server" if local == hexport else "client"
        key = "%s %s %s" % (who, side, states.get(state, state))
        out[key] = out.get(key, 0) + 1
    return out


def act(target, page, how, arg):
    if how == "click":
        page.js("setTimeout(() => document.querySelector(%s).click(), 0); true" % json.dumps(arg))
    elif how == "assign":
        page.js("setTimeout(() => location.assign(%s), 0); true" % json.dumps(arg))
    elif how == "click_shelf":
        page.js("setTimeout(() => window.__shelfButton.click(), 0); true")
    elif how == "key":
        target.adb("shell", "input", "keyevent", arg)
    else:
        raise ValueError(how)


def navigate(target, page, label, how, arg, expect=None, limit=90, port=None):
    """One tap, back or home: from the moment it is sent to the new page's first paint."""
    skew = offset(page)
    before = page.js("performance.timeOrigin")
    activity = target.adb("shell", "pidof", APP, check=False)
    engine = target.adb("shell", "pidof", APP + ":engine", check=False)
    target.adb("logcat", "-c")
    sent = time.time() + skew
    act(target, page, how, arg)
    stalls, result = [], None
    while time.time() + skew - sent < limit:
        try:
            origin, path, state = page.js("[performance.timeOrigin, location.pathname, document.readyState]")
        except RuntimeError:
            origin, path, state = before, None, None
        if origin != before and state != "loading" and (expect is None or path == expect):
            result = path
            break
        waited = time.time() + skew - sent
        if port and (not stalls and waited > 1 or stalls and waited - stalls[-1]["after"] > 5):
            stalls.append({"after": round(waited, 2), "connections": count(target, port, activity, engine)})
        time.sleep(.05)
    if result is None:
        # Who had the key: Parseh's window or another (a system sheet takes Android's back first).
        focus = [line.strip() for line in target.adb("shell", "dumpsys", "window", check=False).splitlines()
                 if "mCurrentFocus" in line or "mFocusedApp" in line]
        return {"label": label, "stuck": True, "after": limit, "stalls": stalls,
                "path": page.js("location.pathname"), "focus": focus,
                "back_reached_parseh": "back" in marks(target)}
    if how == "key":
        back = marks(target).get("back")
        if back and back[0][1]:
            sent = back[0][1] / 1000
    timing = until("first paint", lambda: page.js("""(() => {
        const n = performance.getEntriesByType('navigation')[0];
        const p = performance.getEntriesByName('first-contentful-paint')[0];
        if (!n || !p) return null;
        const slow = performance.getEntriesByType('resource').filter(r => r.duration > 300)
            .map(r => [r.name.replace(location.origin, ''), Math.round(r.startTime), Math.round(r.duration)]);
        return {origin: performance.timeOrigin, fetch: n.fetchStart, request: n.requestStart,
                first_byte: n.responseStart, response_end: n.responseEnd, dom: n.domContentLoadedEventEnd,
                paint: p.startTime, slow: slow};
    })()"""), 30)
    start = timing["origin"] / 1000
    return {"label": label, "path": result,
            "to_navigation_ms": round((start - sent) * 1000),
            "queued_ms": round(timing["request"] - timing["fetch"]),
            "ttfb_ms": round(timing["first_byte"] - timing["request"]),
            "response_ms": round(timing["response_end"] - timing["request"]),
            "to_paint_ms": round((start - sent) * 1000 + timing["paint"]),
            "slow_fetches": timing["slow"], "stalls": stalls}


def summary(rows):
    done = [r for r in rows if not r.get("stuck")]
    worst = max(done, key=lambda r: r["to_paint_ms"]) if done else None
    return {"count": len(rows), "stuck": sum(1 for r in rows if r.get("stuck")),
            "median_paint_ms": sorted(r["to_paint_ms"] for r in done)[len(done) // 2] if done else None,
            "worst": worst and {k: worst[k] for k in ("label", "to_navigation_ms", "ttfb_ms", "to_paint_ms")}}


def round_trip(target, page, port, shelf="/m/books/", add="/m/books/add/"):
    """Shelf, an add page, back with the page's own back, again with Android's back, settings, home."""
    rows = []
    page.goto(shelf)

    def step(label, how, arg, expect):
        row = navigate(target, page, label, how, arg, expect, port=port)
        rows.append(row)
        print("  %-38s %s" % (label, "STUCK at %s; back reached Parseh: %s; focus: %s" % (
              row["path"], row.get("back_reached_parseh"), row.get("focus")) if row.get("stuck") else "%5d ms to paint (navigation after %d ms, "
              "first byte %d ms)" % (row["to_paint_ms"], row["to_navigation_ms"], row["ttfb_ms"])), flush=True)
        return row

    step("shelf -> add page (tap)", "assign", add, add)
    step("add page -> back (page's back)", "click", ".af-back", None)
    if page.js("location.pathname") != shelf:
        page.goto(shelf)
    step("shelf -> add page (tap)", "assign", add, add)
    step("add page -> Android back", "key", "KEYCODE_BACK", None)
    if page.js("location.pathname") != shelf:
        page.goto(shelf)
    step("shelf -> add page (tap)", "assign", add, add)
    page.js("document.querySelector('.af-more').click(); true")
    until("the add page's menu", lambda: page.js("[...document.querySelectorAll('.dk-sheet.dk-in button')]"
                                                  ".some(b => b.textContent.trim() === 'Back to the shelf')"))
    page.js("window.__shelfButton = [...document.querySelectorAll('.dk-sheet.dk-in button')]"
            ".find(b => b.textContent.trim() === 'Back to the shelf'); true")
    # The add-exercises page's shelf button opens /exercises/, not /m/decks/: any new page counts.
    step("add page -> Back to the shelf", "click_shelf", None, None)
    step("shelf -> settings (tap)", "assign", "/m/settings/", None)
    step("settings -> home", "assign", "/", "/")
    return rows


def measure(serial, apk, out, big_books=300, films=10):
    """Exploration run: every number above, written to OUT/results.json."""
    from contextlib import ExitStack
    import tempfile
    from acceptance import Target, pair_partner, start_partner
    from locked_sync import Computer, MIB
    target = Target(serial)
    out.mkdir(parents=True, exist_ok=True)
    results = {"cold": [], "rounds": {}}

    def save():
        (out / "results.json").write_text(json.dumps(results, indent=1))

    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parseh-responsive-")))
        target.adb("install", "-t", str(apk))
        stack.callback(pull, target, out / "device")
        enable(target)
        target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
        target.adb("logcat", "-c")
        results["cold"].append(cold_start(target, "first"))
        print("first start", results["cold"][-1], flush=True)
        for _ in range(5):
            results["cold"].append(cold_start(target, "cold"))
            print("cold start", results["cold"][-1], flush=True)
        for _ in range(3):
            results["cold"].append(cold_start(target, "page"))
            print("page process only", results["cold"][-1], flush=True)
        save()
        page = target.page(stack)
        port = int(page.js("location.port"))
        results["rounds"]["idle"] = []
        for n in range(3):
            print("idle round", n + 1, flush=True)
            results["rounds"]["idle"] += round_trip(target, page, port)
            results["rounds"]["idle"] += round_trip(target, page, port, "/m/decks/", "/m/decks/add/")
            save()
        host = Computer(tmp)
        partner_port, api = start_partner(stack, apk, tmp, host.prepare,
                                          Path(__file__).with_name("paced_computer.py").resolve())
        page.api("/m/holds/api/light", {"kinds": {"book": False, "video": False}})
        for i in range(big_books):
            host.seed("book", "shelf-book-%03d" % i, 256 << 10, 0)
        for i in range(films):
            host.seed("film", "shelf-film-%02d" % i, 8 * MIB, 2.0)
        peer = pair_partner(target, page, stack, partner_port, api)
        sync_start = time.time()
        page.api("/settings/api/devices/sync-now", {"partner": peer})
        results["rounds"]["sync"] = []
        n = 0
        while True:
            work = page.api("/__work")
            if not work.get("busy") and n >= 1 and not work.get("work"):
                break
            n += 1
            print("sync round", n, "at", round(time.time() - sync_start), "s", json.dumps(work)[:200], flush=True)
            results["rounds"]["sync"] += round_trip(target, page, port, *(("/m/books/", "/m/books/add/"),
                                                    ("/m/decks/", "/m/decks/add/"))[n % 2])
            save()
            if time.time() - sync_start > 1800:
                break
        results["sync_seconds"] = round(time.time() - sync_start)
        for name, rows in results["rounds"].items():
            results.setdefault("summary", {})[name] = summary(rows)
        save()
        print(json.dumps(results["summary"], indent=1), flush=True)


# The person's limits (the owner, 2026-12-01: back and home must work at once). A tap that paints within a
# second keeps the person's flow of thought; on these emulators a tap paints in 0.1-0.2 s, so 1 s leaves room
# for a slower device without hiding a stall. A sync shares the CPU with the page, so it gets 2 s.
TAP_LIMIT_MS = 1000
SYNC_TAP_LIMIT_MS = 2000
# From the launcher's tap to the first page drawn, nothing running: 1.2 s here, 4.5 s with the CPU held to two cores.
COLD_LIMIT_S = 6


def after_exercises(target, page, port):
    """The sequence that showed the hub's 15 s font swap: an add, its shelf button, a while on that shelf, home."""
    page.goto("/m/decks/add/")
    page.js("document.querySelector('.af-more').click(); true")
    until("the add page's menu", lambda: page.js("[...document.querySelectorAll('.dk-sheet.dk-in button')]"
                                                  ".some(b => b.textContent.trim() === 'Back to the shelf')"))
    page.js("window.__shelfButton = [...document.querySelectorAll('.dk-sheet.dk-in button')]"
            ".find(b => b.textContent.trim() === 'Back to the shelf'); true")
    rows = [navigate(target, page, "add exercises -> Back to the shelf", "click_shelf", None, None, port=port)]
    time.sleep(90)
    rows.append(navigate(target, page, "exercises -> settings (tap)", "assign", "/m/settings/", None, port=port))
    rows.append(navigate(target, page, "settings -> home, after 90 s on Exercises", "assign", "/", "/", port=port))
    return rows


def check(target, page, stack, apk, root):
    """Acceptance: fails when a tap, back or home, or a cold start, keeps the person waiting."""
    from acceptance import pair_partner, start_partner
    from locked_sync import Computer, MIB
    problems = []
    # Asked once, when the first sync starts: Android's back answers that box, not the page under it.
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    for n in range(3):
        cold = cold_start(target, "cold")["phases"]
        print("Cold start %d: %s" % (n + 1, cold), flush=True)
        if cold.get("page visible", 1e9) > COLD_LIMIT_S:
            problems.append("cold start %d drew its first page after %.1f s" % (n + 1, cold["page visible"]))
    page = target.page(stack)
    port = int(page.js("location.port"))

    def judge(rows, limit, when):
        for row in rows:
            if row.get("stuck"):
                problems.append("%s %s: nothing after %d s" % (when, row["label"], row["after"]))
            elif row["to_paint_ms"] > limit:
                problems.append("%s %s: %d ms to paint (navigation after %d ms, first byte %d ms)" % (
                    when, row["label"], row["to_paint_ms"], row["to_navigation_ms"], row["ttfb_ms"]))

    print("Idle:", flush=True)
    judge(round_trip(target, page, port) + round_trip(target, page, port, "/m/decks/", "/m/decks/add/"),
          TAP_LIMIT_MS, "idle")
    judge(after_exercises(target, page, port), TAP_LIMIT_MS, "idle")
    host = Computer(root)
    partner_port, api = start_partner(stack, apk, root, host.prepare,
                                      Path(__file__).with_name("paced_computer.py").resolve())
    page.api("/m/holds/api/light", {"kinds": {"book": False, "video": False}})
    for i in range(120):
        host.seed("book", "shelf-book-%03d" % i, 256 << 10, 0)
    for i in range(4):
        host.seed("film", "shelf-film-%02d" % i, 8 * MIB, 2.0)
    peer = pair_partner(target, page, stack, partner_port, api)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    print("While syncing:", flush=True)
    rounds = 0
    while rounds < 6 and (rounds == 0 or page.api("/__work").get("busy")):
        rounds += 1
        judge(round_trip(target, page, port, *(("/m/books/", "/m/books/add/"), ("/m/decks/", "/m/decks/add/"))[rounds % 2]),
              SYNC_TAP_LIMIT_MS, "syncing")
    assert not problems, "Parseh kept the person waiting:\n  " + "\n  ".join(problems)
    print("PASS: cold starts, taps, back and home answer within their limits, idle and while syncing", flush=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--books", type=int, default=300)
    parser.add_argument("--films", type=int, default=10)
    args = parser.parse_args()
    measure(args.serial, args.app, args.out, args.books, args.films)


def trace(page, action, seconds=30, out=None):
    """A renderer trace (Chrome's Performance panel) around ACTION, and the main thread's longest tasks."""
    sock = page.socket
    page.counter += 1
    start_id = page.counter
    sock.send(json.dumps({"id": start_id, "method": "Tracing.start", "params": {
        "categories": "devtools.timeline,disabled-by-default-devtools.timeline,blink.user_timing,loading,"
                      "v8.execute,blink,cc,gpu,toplevel,disabled-by-default-devtools.timeline.frame",
        "transferMode": "ReportEvents"}}))
    events = []
    while True:
        message = json.loads(sock.recv(timeout=40))
        if message.get("id") == start_id:
            break
    action()
    end = time.time() + seconds
    while time.time() < end:
        try:
            message = json.loads(sock.recv(timeout=.5))
        except TimeoutError:
            continue
        if message.get("method") == "Tracing.dataCollected":
            events += message["params"]["value"]
    page.counter += 1
    sock.send(json.dumps({"id": page.counter, "method": "Tracing.end"}))
    while True:
        message = json.loads(sock.recv(timeout=60))
        if message.get("method") == "Tracing.dataCollected":
            events += message["params"]["value"]
        if message.get("method") == "Tracing.tracingComplete":
            break
    if out:
        out.write_text(json.dumps({"traceEvents": events}))
    return events


def long_tasks(events, threshold_ms=200):
    """The renderer main thread's tasks over THRESHOLD, with what ran inside each."""
    main = {(e["pid"], e["tid"]) for e in events if e.get("name") == "thread_name"
            and e.get("args", {}).get("name") == "CrRendererMain"}
    rows = []
    tasks = [e for e in events if (e.get("pid"), e.get("tid")) in main and e.get("ph") == "X"
             and e.get("name") in ("RunTask", "ThreadControllerImpl::RunTask") and e.get("dur", 0) > threshold_ms * 1000]
    for task in tasks:
        inside = [e for e in events if (e.get("pid"), e.get("tid")) == (task["pid"], task["tid"]) and e.get("ph") == "X"
                  and task["ts"] <= e["ts"] < task["ts"] + task["dur"] and e is not task and e.get("dur", 0) > 50_000]
        rows.append({"ts": task["ts"], "ms": round(task["dur"] / 1000), "inside": [
            (e["name"], round(e["dur"] / 1000), (e.get("args", {}).get("data") or {}).get("url", "")
             or (e.get("args", {}).get("data") or {}).get("functionName", "")) for e in inside[:12]]})
    return rows
