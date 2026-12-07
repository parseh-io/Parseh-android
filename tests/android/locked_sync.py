# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen-off exchanges, recovery and a long periodic worker on a disposable emulator."""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import time
import wave
from urllib.parse import quote

from acceptance import APP, document, pair_partner, start_partner, until
from bridge_acceptance import tap
from workflows import scheduler_job


MIB = 1 << 20
STORE = "no_backup/parseh/"
FGS_ID = "2"
PERMISSION = "android.permission.POST_NOTIFICATIONS"


class Computer:
    def __init__(self, root):
        self.root = root
        self.tree = None
        self.pacing = {}
        self.film = root / "fixture.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=64x64:d=1",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(self.film)], check=True)
        (root / "chunks.jsonl").touch()
        (root / "uploads.jsonl").touch()
        self.pace({})

    def prepare(self, tree):
        self.tree = tree

    def pace(self, values):
        self.pacing.update(values)
        staged = self.root / "pace.tmp"
        staged.write_text(json.dumps(self.pacing))
        staged.replace(self.root / "pace.json")

    def seed(self, kind, name, size, delay, tree=None):
        # Valid local films and narrations. MP4's free atom allows a small, playable
        # movie to exercise the same multi-chunk transport as a large recording.
        shelf = "books/english" if kind == "book" else "youtube/videos/english"
        tree = tree or self.tree
        destination = tree / shelf / name
        # A pairing/foreground sync may already be scanning the computer. Publish
        # the finished unit in one rename after its pacing rule is in effect.
        folder = destination.with_name("." + name)
        folder.mkdir(parents=True)
        if kind == "book":
            (folder / "book.json").write_text(json.dumps(dict(
                slug=name, title=name, title_latin=name, language="en", main="main.tex", audio="voice.wav")))
            (folder / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n" + name +
                                             "\n\\end{document}\n")
            with wave.open(str(folder / "voice.wav"), "wb") as audio:
                audio.setparams((1, 2, 8000, 0, "NONE", ""))
                audio.writeframes(os.urandom(size - 44))
            media = folder / "voice.wav"
        else:
            (folder / "video.json").write_text(json.dumps(dict(
                id=name, kind="video", title=name, language="en", channel="Lock test", url="")))
            (folder / "annotations.json").write_text('{"segments":[]}')
            media = folder / "media.mp4"
            clip = self.film.read_bytes()
            with media.open("wb") as out:
                out.write(clip)
                out.write(struct.pack(">I4s", size - len(clip), b"free"))
                out.write(os.urandom(size - len(clip) - 8))
        manifest = {}
        for path in folder.iterdir():
            with path.open("rb") as data:
                manifest[str(destination.relative_to(tree) / path.name)] = hashlib.file_digest(data, "sha256").hexdigest()
        sha = manifest[str(destination.relative_to(tree) / media.name)]
        self.pace({sha: delay})
        folder.rename(destination)
        return manifest, sha

    def chunks(self, digests, log="chunks.jsonl"):
        rows = [json.loads(line) for line in (self.root / log).read_text().splitlines() if line]
        return [row for row in rows if row[1] in digests]


def engine(target):
    return target.adb("shell", "pidof", APP + ":engine", check=False)


def foreground_service(target):
    dump = target.adb("shell", "dumpsys", "activity", "services", APP + "/.EngineService")
    if "isForeground=true" in dump:
        types = re.search(r"isForeground=true[^\n]*types=(0x[0-9a-fA-F]+)", dump)
        # dataSync (0x1) for work; specialUse (0x40000000) while Parseh is kept in recent apps (build 4),
        # which has no daily limit and holds the same work.
        assert types and int(types[1], 16) & 0x40000001, "foreground EngineService lacks dataSync and specialUse"
        return True
    return False


def active_notification(target):
    """The ongoing work card, if any. Build 4's "Parseh is ready" card (same id, kept in recent apps) is not work."""
    keys = target.adb("shell", "cmd", "notification", "list").splitlines()
    for key in keys:
        if key.split("|")[1:3] == [APP, FGS_ID]:
            dump = target.adb("shell", "cmd", "notification", "get", shlex.quote(key), check=False)
            if "android.title=String (Parseh is ready)" not in dump and "channel=parseh-ready" not in dump:
                return key
    return None


def kept(target):
    """Build 4: Parseh in recent apps holds its engine in a quiet foreground service with the ready card."""
    services = target.adb("shell", "dumpsys", "activity", "services", APP)
    record = services.split(APP + "/.EngineService", 1)
    head = record[1].split("ServiceRecord{", 1)[0] if len(record) == 2 else ""
    return "isForeground=true" in head and "channel=parseh-ready" in head


def released(target):
    """The work let go: no work card, and the service stopped or back to the ready card."""
    return not active_notification(target) and (not foreground_service(target) or kept(target))


def work_door(page):
    """Parseh reports its work at /__work. The shell's notification follows that snapshot."""
    assert page.js("fetch('/__work').then(r => r.ok)"), "Parseh does not answer /__work"


def card(target, key):
    """The ongoing notification's title, text and progress (permille), as Android holds it."""
    dump = target.adb("shell", "cmd", "notification", "get", shlex.quote(key))
    def extra(name):
        found = re.search(r"android\." + name + r"=(?:String )?\((.*)\)\s*$", dump, re.MULTILINE)
        return found[1] if found else None
    progress = re.search(r"android\.progress=(?:Integer )?\(?(\d+)", dump)
    return extra("title"), extra("text"), int(progress[1]) if progress else None, dump


def assert_progress_card(target, key, title, line):
    """The notification names the partner, the direction, the shelf title and the byte count."""
    shown_title, text, permille, dump = card(target, key)
    assert shown_title and title in shown_title, dump[:3000]
    assert text and re.search(line, text) and " of " in text and "MiB" in text, dump[:3000]
    assert permille is not None, dump[:3000]
    return shown_title, text


def sleep_screen(target):
    target.adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
    until("display to fall asleep", lambda: asleep(target))


def asleep(target):
    return "mWakefulness=Asleep" in target.adb("shell", "dumpsys", "power")


def transfer_wake_lock(power):
    active = power.partition("\nWake Locks:")[2].partition("\nSuspend Blockers:")[0]
    return bool(re.search(r"^\s*PARTIAL_WAKE_LOCK\s+'Parseh:transfer'\s", active, re.MULTILINE))


def wake(target):
    target.adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    target.adb("shell", "wm", "dismiss-keyguard")


def marker(target):
    tag = "lock-" + str(time.monotonic_ns())
    target.adb("shell", "log", "-t", "ParsehAcceptance", tag)
    return tag


def same_page(target, page, path, token, log_marker):
    until("original editor and unsaved field after unlock", lambda:
          page.js("[document.hidden, location.pathname, window.lockToken, "
                  "document.querySelector('#src')?.value.endsWith(window.lockToken), "
                  "window.lockLandscape === (innerWidth > innerHeight)]") == [False, path, token, True, True])
    logs = target.adb("logcat", "-d", "-s", "ParsehAcceptance:I", "ParsehActivity:I")
    assert log_marker in logs and "Showing startup splash" not in logs.split(log_marker)[-1], logs[-1500:]


def device_files(target, manifest):
    paths = [STORE + path for path in manifest]
    result = target.adb("shell", "run-as", APP, "sha256sum", *paths, check=False)
    return {name.removeprefix(STORE): digest
            for digest, name in re.findall(r"^([0-9a-f]{64})\s+(\S+)$", result, re.MULTILINE)}


def check_files(target, manifest):
    actual = device_files(target, manifest)
    assert actual == manifest, {p: (sha, actual.get(p)) for p, sha in manifest.items() if actual.get(p) != sha}


def partial(target, sha):
    value = target.adb("shell", "run-as", APP, "stat", "-c", "%s",
                       STORE + "config/sync/incoming/" + sha + ".part", check=False)
    return int(value) if value.isdecimal() else 0


def verify_offsets(rows, digest, end, partial_at_cut=None):
    expected = 0
    for _, _, offset, count in (r for r in rows if r[1] == digest):
        if offset == expected:
            expected += count
        else:
            # The request in flight when Android killed the receiver can be retried.
            assert offset == partial_at_cut and offset + count == expected, (
                "already committed bytes requested again", digest, offset, partial_at_cut, expected)
            partial_at_cut = None
    assert expected == end, (digest, expected, end)


def idle(target, page, stack, path, token):
    # The recovery returns once its film is on disk; its sync can still be ending (a few seconds on a0.8.1).
    # The idle lock starts from an app with no work, then asserts the release as before.
    until("the previous sync to end before the idle lock", lambda: released(target), 120)
    mark = marker(target)
    pid = engine(target)
    sleep_screen(target)
    time.sleep(4)
    assert released(target)
    assert not transfer_wake_lock(target.adb("shell", "dumpsys", "power"))
    wake(target)
    same_page(target, page, path, token, mark)
    assert engine(target) == pid

    # Build 4: while Parseh is in recent apps a long idle lock keeps the engine, quietly: no work card, no CPU lock.
    # (Coming back to the page asks for a sync with the paired computer: that work may run, then it must let go.)
    sleep_screen(target)
    for _ in range(60):
        assert engine(target) == pid, "the kept engine was replaced while locked"
        assert foreground_service(target), "the kept engine lost its foreground service while locked"
        time.sleep(1)
    until("the kept engine idle again while locked", lambda: released(target), 120)
    assert asleep(target) and engine(target) == pid
    until("no CPU lock once idle", lambda: not transfer_wake_lock(target.adb("shell", "dumpsys", "power")), 30)
    # Removed from recent apps, the idle engine goes; the editor and its draft come back on the next start.
    wake(target)
    # Waking shows the page, and the page asks the computer for a sync: let that work end first, so that it is
    # the idle engine that leaves (the card stays away for five seconds in a row).
    quiet = time.monotonic() + 120
    calm = 0
    while calm < 5:
        calm = calm + 1 if released(target) else 0
        assert time.monotonic() < quiet, "the sync asked on waking did not end"
        time.sleep(1)
    from acceptance import leave_recents
    leave_recents(target)
    sleep_screen(target)
    end = time.monotonic() + 150
    while engine(target):
        assert not active_notification(target), "idle screen-off work card"
        assert time.monotonic() < end, "idle engine stayed alive after leaving recent apps"
        time.sleep(1)
    assert asleep(target) and not active_notification(target) and not foreground_service(target)
    assert not transfer_wake_lock(target.adb("shell", "dumpsys", "power"))
    wake(target)
    target.open()
    page = target.page(stack)
    until("persisted editor and draft after idle engine shutdown", lambda:
          page.js("location.pathname === " + json.dumps(path) +
                  " && document.querySelector('#src')?.value.endsWith(" + json.dumps(token) + ")"))
    print("PASS: idle short lock preserved the live editor without a splash; a long idle lock kept the engine "
          "quietly; out of recent apps the engine stopped, and the saved draft came back", flush=True)
    return page


def first_sync(target, page, stack, host, port, api, path, token, denied):
    manifest, digests = {}, set()
    names = {"book": [], "film": []}
    for i in range(6):
        for kind in names:
            name = "lock-%s-%02d" % (kind, i)
            files, sha = host.seed(kind, name, 4 * MIB, 4.3)
            names[kind].append(name)
            manifest.update(files)
            digests.add(sha)
    peer = pair_partner(target, page, stack, port, api)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("first authenticated media chunk requested", lambda: host.chunks(digests), 120)
    mark = marker(target)
    sleep_screen(target)
    locked = time.monotonic()
    until("active screen-off foreground service", lambda: foreground_service(target), 15)
    if denied:
        assert not active_notification(target), "denied notification appeared in drawer"
        active_apps = target.adb("shell", "dumpsys", "activity", "services")
        section = active_apps.partition("Active foreground apps - user 0:")[2]
        assert re.search(r"^\s*#\d+: io\.parseh\.app\s*\n\s*mNumActive=[1-9]", section, re.MULTILINE), (
            "Parseh missing from Android's Active Apps while drawer permission was denied", section[:800])
    else:
        key = until("sync foreground notification", lambda: active_notification(target), 20)
        notification = target.adb("shell", "cmd", "notification", "get", shlex.quote(key))
        name = api("/settings/api/devices/state", {})["this"]["name"]
        assert "Parseh is syncing with " + name in notification, notification[:3000]
        work_door(page)
        def receiving():
            text = card(target, active_notification(target) or key)[1] or ""
            return text.startswith("Receiving lock-") and "MiB" in text
        until("notification with the shelf title and bytes received", receiving, 30)
        print("Notification:", assert_progress_card(target, active_notification(target) or key,
                                                    "Parseh is syncing with " + name, r"^Receiving lock-"), flush=True)
    last_report = locked
    while len(host.chunks(digests)) < 48:
        elapsed = time.monotonic() - locked
        assert elapsed < 560, f"locked transfer stalled after {len(host.chunks(digests))} chunk requests"
        power = target.adb("shell", "dumpsys", "power")
        assert "mWakefulness=Asleep" in power and foreground_service(target), f"lost screen-off sync at {elapsed:.1f}s"
        assert transfer_wake_lock(power), f"screen-off transfer has no partial CPU wake lock at {elapsed:.1f}s"
        if time.monotonic() - last_report > 60:
            print(f"Locked for {elapsed:.1f}s, computer served {len(host.chunks(digests))}/48 MiB requests", flush=True)
            last_report = time.monotonic()
        time.sleep(2)
    rows = host.chunks(digests)
    assert rows[-1][0] - locked >= 180, "exchange finished before three minutes of screen-off time"
    for sha in digests:
        verify_offsets(rows, sha, 4 * MIB)
    until("sync to release its foreground service and notification while locked", lambda: released(target), 100)
    assert asleep(target)
    assert not transfer_wake_lock(target.adb("shell", "dumpsys", "power")), "finished transfer retained CPU lock"
    check_files(target, manifest)
    wake(target)
    same_page(target, page, path, token, mark)
    for kind, shelf in [("book", "/m/books/"), ("film", "/m/videos/")]:
        page.goto(shelf)
        visible = page.js("document.body.innerText")
        assert all(name in visible for name in names[kind]), (shelf, visible[-1200:])
    print(f"PASS: {len(manifest)} files including 6 narrations and 6 films agree byte for byte; both shelves "
          f"populated after {rows[-1][0]-locked:.1f}s of locked transfer, notification cleared and editor retained",
          flush=True)
    return peer


def visible_sync(target, page, stack, host, port, api):
    """With the app on screen, the page's own busy() line reaches the ongoing notification."""
    files, sha = host.seed("film", "visible-film", 8 * MIB, 1.5)
    peer = pair_partner(target, page, stack, port, api)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("first media chunk of the visible sync", lambda: host.chunks({sha}), 120)
    key = until("ongoing notification while the app is on screen", lambda: active_notification(target), 20)
    said = []
    def page_line():
        title, text, permille, _ = card(target, active_notification(target) or key)
        said[:] = [title, text, permille]
        return text and text.startswith("The first sync brings everything this device keeps")
    until("the page's own line in the notification", page_line, 60)
    print("Notification with the page's line:", said, flush=True)
    until("visible sync to finish and release its notification", lambda: released(target), 150)
    check_files(target, files)
    print("PASS: the page's busy() line showed in the ongoing notification; idle released the service", flush=True)
    return peer


def kill_and_resume(target, page, stack, host, peer, denied):
    size = 12 * MIB
    files, sha = host.seed("film", "lock-recovery", size, 3)
    page.goto("/m/books/")
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    try:
        until("recovery transfer started", lambda: partial(target, sha) >= MIB, 120)
    except AssertionError as error:
        error.add_note(f"Recovery requests={host.chunks({sha})}, partial={partial(target, sha)}, "
                       f"committed shelf files={device_files(target, files)}")
        raise
    sleep_screen(target)
    until("protected transfer to interrupt", lambda: foreground_service(target))
    if not denied:
        key = until("visible ongoing notification", lambda: active_notification(target))
        notification = target.adb("shell", "cmd", "notification", "get", shlex.quote(key))
        title = re.search(r"android\.title=(?:String )?\(([^)]+)\)", notification)
        assert title and "sync" in title[1].lower(), notification[:2500]
        wake(target)
        target.adb("shell", "cmd", "statusbar", "expand-notifications")
        tap(target, title[1])
        try:
            until("foreground notification opened Your computers", lambda:
                  page.js("location.pathname === '/m/settings/devices/' && !document.hidden"))
        except AssertionError as error:
            xml = target.adb("shell", "uiautomator dump /data/local/tmp/parseh-shade.xml >/dev/null && "
                             "cat /data/local/tmp/parseh-shade.xml", check=False)
            error.add_note("On screen: " + repr(re.findall(r'(?:text|content-desc)="([^"]+)"', xml)[:40]))
            error.add_note("Page: " + repr(page.js("[location.pathname, document.hidden]")))
            raise
        sleep_screen(target)
    else:
        assert not active_notification(target)
    old = engine(target)
    assert old
    target.adb("shell", "am", "kill", APP)
    if engine(target) == old:
        # Android's am kill normally spares a foreground service. Freeze this
        # receiver before sampling its committed offset and killing it for real.
        target.adb("shell", "run-as", APP, "kill", "-STOP", old, check=False)
    written = partial(target, sha)
    n_requests = len(host.chunks({sha}))
    if engine(target) == old:
        target.adb("shell", "run-as", APP, "kill", "-9", old)
    assert 0 < written < size
    until("engine process really died", lambda: engine(target) != old)
    wake(target)
    target.open()
    page = target.page(stack)
    until("reopen automatically resumed and completed the film", lambda: device_files(target, files) == files, 150)
    rows = host.chunks({sha})
    assert rows[n_requests:] and rows[n_requests][2] >= written
    verify_offsets(rows, sha, size, written)
    print(f"PASS: killed engine {old} after {written} committed bytes, next request at offset "
          f"{rows[n_requests][2]}; recovered film matched the computer", flush=True)
    return page


@contextmanager
def hourly_clock(target):
    original = int(target.adb("shell", "date", "+%s"))
    auto = target.adb("shell", "settings", "get", "global", "auto_time")
    start = time.monotonic()
    def set_hour(hours):
        epoch = original + time.monotonic() - start + hours * 3700
        target.adb("shell", "cmd", "alarm", "set-time", str(int(epoch * 1000)))
    target.adb("shell", "settings", "put", "global", "auto_time", "0")
    try:
        yield set_hour
    finally:
        set_hour(0)
        if auto == "null":
            target.adb("shell", "settings", "delete", "global", "auto_time")
        else:
            target.adb("shell", "settings", "put", "global", "auto_time", auto)


def removed_at_once(target, leave_recents):
    """Parseh opened and taken out of recent apps before it is ready, until Android ends it as "remove task"."""
    def removals():
        dump = target.adb("shell", "dumpsys", "activity", "exit-info", APP)
        return len(re.findall("process=" + re.escape(APP) + r" reason=10 \(USER REQUESTED\) subreason=22", dump))
    before = removals()
    for _ in range(5):
        target.adb("shell", "am", "start", "-n", APP + "/.MainActivity")
        time.sleep(1.5)
        leave_recents(target)
        try:
            until("Android to end Parseh as removed from recent apps", lambda: removals() > before, 10)
            return
        except AssertionError:
            continue
    raise AssertionError("Android never ended Parseh as removed from recent apps")


def worker(target, page, host, denied, force_timeout):
    assert page.js("ParsehApp.setBackgroundSync('hourly-any')") == "hourly-any"
    # The hourly worker is for when Parseh is not open: out of recent apps (build 4 keeps it while it is there).
    from acceptance import leave_recents
    leave_recents(target)
    # A person may also open Parseh and swipe it away at once: Android then ends its process as "remove task",
    # which WorkManager would take for a force stop, stopping the next hourly run (ParsehApplication).
    removed_at_once(target, leave_recents)
    sleep_screen(target)
    until("idle process stopped before hourly run", lambda: not engine(target), 150)
    size = 40 * MIB
    chunk_delay = 17
    files, sha = host.seed("film", "lock-hourly", size, chunk_delay)
    # Keep Android's decision across ten minutes of unrelated emulator log traffic.
    trace_path = host.root / "hourly.log"
    with trace_path.open("w") as out, hourly_clock(target) as set_hour, ExitStack() as cleanup:
        stream = subprocess.Popen(["adb", "-s", target.serial, "logcat", "-T", "1", "-s", "Parseh:I",
                                   "WM-WorkerWrapper:I", "WM-Processor:I"], stdout=out)
        cleanup.callback(stream.wait, 8)
        cleanup.callback(stream.terminate)
        def evidence():
            lines = [line for line in trace_path.read_text().splitlines() if "Hourly sync worker " in line
                     or "deferred foreground sync" in line or "ForegroundServiceStartNotAllowedException:" in line
                     or "stopping reason" in line.lower()]
            scheduler = target.adb("shell", "dumpsys", "jobscheduler", APP)
            history = scheduler.partition("Job history:")[2]
            return lines + [line.strip() for line in history.splitlines() if APP + "/" in line and
                            re.search(r"\b(?:START|STOP)(?:-P)?:", line)]

        def run_hour(hour):
            args = until("periodic job scheduled", lambda: scheduler_job(target), 60)
            set_hour(hour)
            answer = target.adb("shell", "cmd", "jobscheduler", "run", "-f", *args)
            assert "Running job" in answer, answer
            return args
        first_job = run_hour(1)
        until("headless hourly worker pulled its first media chunk", lambda: host.chunks({sha}), 150)
        start = time.monotonic()
        last_report = start
        hour = 1
        resumed_at = None
        timeout_sent = False
        waited_for_retry = False
        saw_foreground = False
        while True:
            rows = host.chunks({sha})
            elapsed = time.monotonic() - start
            if len(rows) >= size // MIB and device_files(target, files) == files:
                break
            assert elapsed < 900 and asleep(target), f"hourly run stopped at offset {rows[-1][2]} after {elapsed:.1f}s"
            pid = engine(target)
            if force_timeout and elapsed >= 615 and not timeout_sent and resumed_at is None and pid:
                # Sample the durable prefix while the COMPUTER is still pacing the next reply.
                # WorkManager can restart in under a second without an observable no-PID interval.
                if time.monotonic() - rows[-1][0] >= chunk_delay / 3:
                    time.sleep(.25)
                    continue
                promoted = foreground_service(target)
                resumed_at = partial(target, sha)
                assert resumed_at == rows[-1][2] and 0 < resumed_at < size
                print(f"Forcing Android JobScheduler timeout after {elapsed:.1f}s, foreground={promoted}, "
                      f"durable bytes={resumed_at}, in-flight offset={rows[-1][2]}", flush=True)
                target.adb("shell", "cmd", "jobscheduler", "timeout", *first_job)
                timeout_sent = True
                until("Android delivered STOP_REASON_TIMEOUT", lambda:
                      any("worker stopped: reason=3," in line for line in evidence()), 30)
                if not promoted:
                    until("Android released the stopped worker's engine", lambda: engine(target) != pid, 35)
                pid = engine(target)
            if not pid and not waited_for_retry:
                if len(rows) >= size // MIB and device_files(target, files) == files:
                    break  # The service finished between the hash check and the PID check.
                # Android may end the job at its platform execution limit. The app's
                # former nine-minute timeout must fail, even if another tick could finish it.
                assert elapsed >= 590, f"worker lost a live transfer at {elapsed:.1f}s"
                saved = partial(target, sha)
                assert saved > 0
                if resumed_at is None:
                    resumed_at = saved
                else:
                    assert resumed_at == saved, (resumed_at, saved)
                waited_for_retry = True
                previous = len(rows)
                print(f"Android ended hourly window after {elapsed:.1f}s with {saved} bytes committed. "
                      f"Waiting for its scheduled retry. Android events={evidence()}", flush=True)
                deadline = time.monotonic() + 75
                while len(host.chunks({sha})) == previous and time.monotonic() < deadline:
                    time.sleep(1)
                if len(host.chunks({sha})) == previous:
                    hour += 1
                    print("No automatic retry in 75s; forcing the next hourly period due", flush=True)
                    run_hour(hour)
                until("next hourly run continued its partial file", lambda: len(host.chunks({sha})) > previous, 120)
                assert host.chunks({sha})[previous][2] >= saved
            if time.monotonic() - last_report >= 60 and engine(target):
                promoted = foreground_service(target)
                saw_foreground |= promoted
                card = active_notification(target)
                if denied:
                    assert not card, "hourly transfer posted a drawer card with permission denied"
                else:
                    assert card, f"missing hourly progress notification, foreground={promoted}"
                    card_dump = target.adb("shell", "cmd", "notification", "get", shlex.quote(card))
                    assert ("Parseh is syncing with " in card_dump or "Parseh is fetching a file from " in card_dump) \
                        and "parseh-sync-active" in card_dump
                    flags = re.search(r"^\s*flags=(.+)$", card_dump, re.MULTILINE)
                    assert flags and "ONGOING_EVENT" in flags[1] and "ONLY_ALERT_ONCE" in flags[1]
                    assert ("FOREGROUND_SERVICE" in flags[1]) == promoted, flags[1]
                print(f"Hourly worker at {elapsed:.1f}s, highest requested offset {rows[-1][2]}, "
                      f"foreground={promoted}, drawer progress={bool(card)}", flush=True)
                last_report = time.monotonic()
            time.sleep(2)
        duration = time.monotonic() - start
        assert duration > 615, f"long worker finished too soon ({duration:.1f}s)"
        verify_offsets(host.chunks({sha}), sha, size, resumed_at)
        until("completed hourly transfer removed its progress notification", lambda: released(target), 30)
        until("idle hourly service released its process", lambda: not engine(target), 140)
        events = evidence()
        if force_timeout:
            # On API 36 only a scheduler timeout or quota expiration permits this
            # handoff. A normally finished worker cannot satisfy the timeout cell.
            assert any("Hourly sync worker stopped:" in line and "allowForegroundContinuation=true" in line
                       for line in events), f"no Android scheduler expiration observed: {events}"
        work_runs = sum("Hourly sync worker started" in line for line in events)
        if not work_runs:
            work_runs = sum(bool(re.search(r"\bSTART(?:-P)?:", line)) for line in events)
        print(f"PASS: real hourly transfer completed after {duration:.1f}s, {work_runs} recorded worker "
              f"execution(s), {hour} hourly period(s) forced due, {size} bytes checked while screen off, "
              f"foreground observed={saw_foreground}, Android scheduling events={events}", flush=True)
    wake(target)


def tasks_on_device(target):
    """Parseh's task records (a0.7.5 lib/tasks.py), read from the device's store."""
    listing = target.adb("shell", "run-as", APP, "sh", "-c",
                         shlex.quote(f"for f in {STORE}config/tasks/*.json; do cat \"$f\"; echo; done"), check=False)
    found = []
    for line in listing.splitlines():
        try:
            found.append(json.loads(line))
        except ValueError:
            pass
    return found


def boot_resume(target, page, host, peer, port):
    """A film being fetched when the device restarts: Parseh goes on with it after the restart, the app unopened."""
    size = 16 * MIB
    page.api("/m/holds/api/light", {"kinds": {"video": True}})
    name = "boot-resume"
    files, sha = host.seed("film", name, size, 4.5)
    owner = "video:english/" + name
    path = "/m/holds/api/unit?owner=" + quote(owner)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("film held without its heavy file", lambda: any(
        f["inner"] == "media.mp4" and not f["here"] for f in page.api(path).get("files", [])), 150)
    until("inventory sync to become idle", lambda: released(target), 80)
    page.api("/m/holds/api/fetch-files", {"unit": owner, "inners": ["media.mp4"]})
    until("fetch to move real bytes", lambda: len(host.chunks({sha})) >= 2, 120)
    pending = page.api("/__work/pending")
    assert pending["pending"] >= 1, pending

    def noted():
        text = target.adb("shell", "run-as", APP, "cat", "no_backup/resume.json", check=False)
        try:
            return json.loads(text).get("pending", 0) >= 1
        except ValueError:
            return False
    until("the shell to note the work that waits", noted, 30)
    before = len(host.chunks({sha}))
    assert device_files(target, files) != files
    print(f"Restarting the device with {before} chunks fetched; Parseh says {pending}", flush=True)
    adb = ["adb", "-s", target.serial]
    subprocess.run(adb + ["reboot"], check=True, timeout=120)
    subprocess.run(adb + ["wait-for-device"], check=True, timeout=600)
    until("adb reverse after the restart", lambda: subprocess.run(
        adb + ["reverse", f"tcp:{port}", f"tcp:{port}"], capture_output=True, timeout=30).returncode == 0, 120)
    until("device booted", lambda: target.adb("shell", "getprop", "sys.boot_completed", check=False) == "1", 600)
    start = time.monotonic()
    until("Parseh to start by itself after the restart", lambda: engine(target), 300)
    started = time.monotonic() - start
    until("the film fetched after the restart, the app unopened", lambda: device_files(target, files) == files, 400)
    done = time.monotonic() - start
    rows = host.chunks({sha})
    assert len(rows) > before, rows
    activities = target.adb("shell", "dumpsys", "activity", "activities")
    assert APP + "/.MainActivity" not in activities, "the app was opened"
    records = tasks_on_device(target)
    print("task records:", [{k: t.get(k) for k in ("id", "kind", "state", "resumed", "line")} for t in records],
          flush=True)
    assert any(t.get("resumed") and t.get("state") == "done" for t in records), records
    print(f"PASS: restarted during a fetch at {before} of {size // MIB} chunks; Parseh started {started:.0f}s after "
          f"boot, unopened, and finished the film {done:.0f}s after boot", flush=True)


def run(target, page, stack, apk, root, denied, cases=None, force_timeout=False):
    cases = cases or ("first", "directions", "recovery", "idle", "hourly")
    stack.callback(wake, target)
    version = page.js("ParsehApp.version()")
    dimensions = page.js("[innerWidth,innerHeight]")
    api_level = target.adb("shell", "getprop", "ro.build.version.sdk")
    print(f"Installed {version}, Android API {api_level}, viewport {dimensions}, "
          f"notification permission {'denied' if denied else 'granted'}", flush=True)
    # The first-job permission dialog is driven by the ordinary paired suite. Here
    # establish both Android permission states before the first sync can post.
    target.adb("shell", "pm", "revoke" if denied else "grant", APP, PERMISSION)
    if denied:
        target.adb("shell", "pm", "set-permission-flags", APP, PERMISSION, "user-set", "user-fixed")
    assert f"{PERMISSION}: granted={str(not denied).lower()}" in target.adb("shell", "dumpsys", "package", APP)
    host = Computer(root)
    port, api = start_partner(stack, apk, root, host.prepare, Path(__file__).with_name("paced_computer.py").resolve())
    policy = page.api("/m/holds/api/light", {"kinds": {"book": False, "video": False}})
    assert policy["holding"]["light"]["kinds"]["book"] is False
    path = "/studio/doc/" + document(page.api, "Screen lock draft") + "/edit"
    page.goto(path)
    token = "locked editor marker"
    page.js("window.lockLandscape = innerWidth > innerHeight; window.lockToken=" + json.dumps(token) +
            "; const field=document.querySelector('#src'); "
            "field.value += window.lockToken; field.dispatchEvent(new Event('input',{bubbles:true})); true")
    draft = page.js("encodeURIComponent('editor:' + location.pathname.replace(/\\/edit$/, ''))")
    until("marker written to Parseh's draft store", lambda: token in json.dumps(page.api("/__drafts/" + draft)))
    if "visible" in cases:
        peer = visible_sync(target, page, stack, host, port, api)
    elif "first" in cases:
        # Disconnect simulated power for the first-sync lock, retaining ADB as
        # the observer. Restore ordinary charging for JobScheduler's hourly test.
        target.adb("shell", "dumpsys", "battery", "unplug")
        try:
            peer = first_sync(target, page, stack, host, port, api, path, token, denied)
        finally:
            target.adb("shell", "dumpsys", "battery", "reset")
    else:
        peer = pair_partner(target, page, stack, port, api)
    if "boot" in cases:
        boot_resume(target, page, host, peer, port)
        return
    if "directions" in cases:
        from transfer_directions import run as directions
        directions(target, page, host, peer, denied)
    if "recovery" in cases:
        page = kill_and_resume(target, page, stack, host, peer, denied)
    if "idle" in cases:
        page.goto(path)
        page.js("window.lockLandscape = innerWidth > innerHeight; window.lockToken = " + json.dumps(token))
        page = idle(target, page, stack, path, token)
    if "hourly" in cases:
        worker(target, page, host, denied, force_timeout)
