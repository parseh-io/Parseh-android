# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen-off user-requested heavy-file download and calls-only upload on the released protocol."""
import hashlib
import json
import re
import tarfile
import time
from urllib.parse import quote

from acceptance import APP, until
from locked_sync import (MIB, STORE, active_notification, assert_progress_card, asleep, card, check_files,
                         foreground_service, released, sleep_screen, verify_offsets, wake, work_door)


SIZE = 16 * MIB
DELAY = 4.5


def locked(target, host, sha, journal, denied, label, expected=None):
    until(f"{label} to exchange a real chunk", lambda: host.chunks({sha}, journal), 120)
    sleep_screen(target)
    start = time.monotonic()
    until(f"foreground service during {label}", lambda: foreground_service(target), 15)
    if not denied:
        until(f"ongoing {label} notification", lambda: active_notification(target), 15)
        if expected:
            title, line = expected
            until(f"{label} notification with its progress", lambda: re.search(
                line, card(target, active_notification(target))[1] or ""), 30)
            print(f"{label} notification:", assert_progress_card(target, active_notification(target), title, line),
                  flush=True)
    while len(rows := host.chunks({sha}, journal)) < SIZE // MIB:
        assert time.monotonic() - start < 180, f"{label} stalled with screen locked"
        power = target.adb("shell", "dumpsys", "power")
        assert "mWakefulness=Asleep" in power and foreground_service(target), f"{label}: foreground lost"
        if not re.search(r"^\s*PARTIAL_WAKE_LOCK\s+'Parseh:transfer'", power, re.MULTILINE):
            now = time.monotonic()
            raise AssertionError(f"{label}: CPU lock lost after {now - start:.1f}s, "
                                 f"{len(rows)} chunks, last chunk {now - rows[-1][0]:.1f}s ago")
        assert bool(active_notification(target)) == (not denied), f"{label}: notification permission"
        time.sleep(2)
    rows = host.chunks({sha}, journal)
    verify_offsets(rows, sha, SIZE)
    duration = rows[-1][0] - start
    assert duration > 35, f"{label} completed after only {duration:.1f}s locked"
    until(f"{label} foreground and notification to end", lambda: released(target), 100)
    power = target.adb("shell", "dumpsys", "power")
    assert not re.search(r"^\s*PARTIAL_WAKE_LOCK\s+'Parseh:transfer'", power, re.MULTILINE), f"{label}: CPU lock retained"
    assert asleep(target)
    wake(target)
    return duration


def after_wake(page, path):
    """A request just after the screen comes back. Since a0.8.5 an open shelf looks at its stamp when it is shown
    again and reloads itself when the shelf moved, as it has after a fetch (Parseh's lib/parseh.js shelfWatch): a
    request in flight across that reload is cut ("Failed to fetch"). It is asked again once the page is back."""
    for attempt in range(4):
        try:
            return page.api(path)
        except RuntimeError as e:
            if "Failed to fetch" not in str(e) or attempt == 3:
                raise
            print(f"the page reloaded itself on being shown again; asking {path} again", flush=True)
            time.sleep(2)
            def back_again():
                try:
                    return page.js("document.readyState === 'complete' && !!window.ParsehPage")
                except RuntimeError:
                    return False
            until("the page back after its reload", back_again, 30)


def shelf_followed(page, name):
    """The Videos shelf left open while a film moved draws itself again once shown (Parseh's shelfWatch). That reload
    cancels a navigation begun just before it, so the page is left only once the shelf shows the film: build 13's first
    whole check went to Books inside those milliseconds and stayed on Videos (31 December 2026)."""
    if page.js("location.pathname") != "/m/videos/":
        return
    def shown():
        try:
            return page.js("document.readyState === 'complete' && !!window.ParsehPage && document.body.innerText"
                           f".includes({json.dumps(name)})")
        except RuntimeError:      # asked while the page was going
            return False
    until(f"the Videos shelf shown again to list {name}", shown, 30)


def fetch_one(target, page, host, peer, denied):
    # Let the normal shelf exchange obtain only the inventory for this film.
    page.api("/m/holds/api/light", {"kinds": {"video": True}})
    name = "lock-individual-file"
    files, sha = host.seed("film", name, SIZE, DELAY)
    owner = "video:english/" + name
    path = "/m/holds/api/unit?owner=" + quote(owner)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    def omitted():
        files = page.api(path).get("files", [])
        return any(f["inner"] == "media.mp4" and not f["here"] for f in files)
    until("film held without its heavy file", omitted, 150)
    until("initial inventory sync to become idle", lambda: released(target), 80)
    assert not host.chunks({sha}), "inventory fetched the bytes before the individual fetch"
    jobs = page.api("/m/holds/api/fetch-files", {"unit": owner, "inners": ["media.mp4"]})["jobs"]
    assert len(jobs) == 1 and jobs[0]["sha"] == sha and jobs[0]["state"] in ("waiting", "fetching"), jobs
    work_door(page)
    duration = locked(target, host, sha, "chunks.jsonl", denied, "individual fetch",
                      ("Parseh is fetching a file from ", r"^(Receiving|Saving) " + name))
    check_files(target, files)
    shelf_followed(page, name)
    assert any(f["inner"] == "media.mp4" and f["here"] for f in after_wake(page, path)["files"])
    page.api("/m/holds/api/light", {"kinds": {"video": False}})
    print(f"PASS: requested a single omitted heavy file, fetched {SIZE} verified bytes under its "
          f"foreground service, still exchanging at {duration:.1f}s locked", flush=True)


def press_at_waking(target, page, folder):
    """A press in the very moment the screen comes back must arrive. The shelf shown again finds itself changed and
    loads itself anew; a browser gives way to the load begun last, so on Parseh 3afc17b5 the press was lost in 12 of
    40 tries (31 December 2026; mended in Parseh's lib/pagezoom.js). Ten presses come from outside, ten are begun by
    the page in the event that shows it. The film's date is moved, not its bytes: the shelf changes, sync has nothing."""
    stamp = "fetch('/api/shelf-stamp?kind=videos', {cache: 'no-store'}).then(r => r.json()).then(j => j.stamp)"
    press = "location.assign('/m/books/')"
    lost = []
    for i in range(20):
        inside = i % 2
        page.goto("/m/videos/")
        before = page.js(stamp)
        time.sleep(.3)   # the page has taken its own stamp at its load
        sleep_screen(target)
        target.adb("shell", "run-as", APP, "touch", STORE + folder + "/video.json")
        if inside:
            page.js("document.addEventListener('visibilitychange', () => { if (!document.hidden) " + press + " }); true")
        wake(target)
        if not inside:
            page.js(f"setTimeout(() => {press}, 0); true")
        time.sleep(.9)
        def rests():
            try:
                return page.js("document.readyState === 'complete' && location.pathname")
            except RuntimeError:      # asked while the page was going
                return None
        at = until("a page after the press at waking", rests, 20)
        assert page.js(stamp) != before, "the shelf had not changed: nothing was tried"
        if at != "/m/books/":
            lost.append(("the page's own" if inside else "outside", i, at))
    assert not lost, f"{len(lost)} of 20 presses at waking were lost to the shelf's own reload: {lost}"
    print("PASS: 20 of 20 presses in the moment of waking arrived, while the shelf had changed under the lock", flush=True)


def upload(target, page, host, peer, denied):
    # Seed a disposable device-only shelf atomically so the scanner sees a whole
    # locally made unit. The only code sending it to the computer is Parseh.
    name = "lock-device-upload"
    seed = host.root / "device-only"
    files, sha = host.seed("film", name, SIZE, DELAY, tree=seed)
    folder = "youtube/videos/english/" + name
    archive = host.root / "device-only.tar"
    with tarfile.open(archive, "w") as tar:
        tar.add(seed / folder, arcname=name)
    target.adb("push", str(archive), "/data/local/tmp/parseh-device-only.tar")
    try:
        stage = "no_backup/test-device-upload"
        target.adb("shell", "run-as", APP, "mkdir", "-p", stage, STORE + "youtube/videos/english")
        target.adb("shell", "cat /data/local/tmp/parseh-device-only.tar | run-as " + APP + " tar -xf - -C " + stage)
        target.adb("shell", "run-as", APP, "mv", stage + "/" + name, STORE + folder)
    finally:
        target.adb("shell", "rm", "-f", "/data/local/tmp/parseh-device-only.tar")
    check_files(target, files)
    assert not (host.tree / folder).exists()
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("computer to accept a real sync.put", lambda: host.chunks({sha}, "uploads.jsonl"), 150)
    work_door(page)
    duration = locked(target, host, sha, "uploads.jsonl", denied, "device upload",
                      ("Parseh is syncing with ", r"^Sending " + name))
    shelf_followed(page, name)
    for rel, expected in files.items():
        with (host.tree / rel).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, rel
    check_files(target, files)
    print(f"PASS: /__work kept the sync busy through its send; computer received {SIZE} verified bytes "
          f"with the engine in the foreground and the screen still locked at {duration:.1f}s", flush=True)
    press_at_waking(target, page, folder)


def run(target, page, host, peer, denied):
    fetch_one(target, page, host, peer, denied)
    upload(target, page, host, peer, denied)
