#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Force a real WorkManager timeout after its eligible transfer passes the Activity's idle grace.

    python3 diagnostics/screen-lock/handoff.py --serial emulator-5566 \
        --app app/build/outputs/apk/debug/app-debug.apk --output build/screen-lock/handoff.json
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/android"))
from acceptance import APP, Target, pair_partner, start_partner, until
from locked_sync import (Computer, MIB, active_notification, check_files, device_files, engine, foreground_service,
                         hourly_clock, partial, sleep_screen, verify_offsets, wake)
from workflows import scheduler_job


def check(serial, app):
    target = Target(serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1"
    assert f"package:{APP}" not in target.adb("shell", "pm", "list", "packages", APP).splitlines()
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parseh-handoff-")))
        apk = Path(shutil.copyfile(app, root / "tested.apk"))
        target.adb("install", "-t", str(apk))
        stack.callback(target.adb, "uninstall", APP, check=False)
        wake(target)
        target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
        target.open()
        page = target.page(stack)
        host = Computer(root)
        port, computer = start_partner(stack, apk, root, host.prepare, ROOT / "tests/android/paced_computer.py")
        peer = pair_partner(target, page, stack, port, computer)
        page.api("/m/holds/api/light", {"kinds": {"video": False}})
        page.api("/settings/api/devices/sync-now", {"partner": peer})
        def initial_finished():
            state = page.api("/settings/api/devices/overview", {})["status"]["partners"].get(peer, {})
            return state.get("last_ok") and state.get("state") == "idle" and not foreground_service(target)
        until("completed initial paired exchange", initial_finished, 120)
        # Wait out the released scheduler's pairing/visibility requests before introducing our unit.
        time.sleep(8)
        until("quiet Activity before hourly run", initial_finished)
        assert page.js("!document.hidden && ParsehApp.setBackgroundSync('hourly-any')") == "hourly-any"
        scheduled = until("periodic WorkManager job registered", lambda: scheduler_job(target), 60)
        def worker_events():
            return [line for line in target.adb("logcat", "-d", "-s", "Parseh:I").splitlines()
                    if "Hourly sync worker" in line]
        target.adb("logcat", "-c")
        set_hour = stack.enter_context(hourly_clock(target))
        set_hour(1)
        size = 16 * MIB
        files, sha = host.seed("film", "hourly-handoff", size, 4.5)
        assert not host.chunks({sha}), "file was requested before the hourly tick"
        answer = target.adb("shell", "cmd", "jobscheduler", "run", "-f", *scheduled)
        assert "Running job" in answer, answer
        until("hourly worker actually started", lambda: any("started" in line for line in worker_events()))
        until("worker dataSync foreground service before screen lock", lambda:
              host.chunks({sha}) and foreground_service(target) and active_notification(target), 120)
        # Restore ordinary wall time after making the first tick due. WorkManager
        # is free to reschedule an interrupted worker; its actual starts are recorded below.
        set_hour(0)
        pid = engine(target)
        assert page.js("!document.hidden")
        stack.callback(wake, target)
        sleep_screen(target)
        locked_at = time.monotonic()

        def protected():
            assert engine(target) == pid and foreground_service(target), "engine changed or lost foreground"
            assert active_notification(target), "ongoing notification disappeared"
            power = target.adb("shell", "dumpsys", "power")
            assert "mWakefulness=Asleep" in power
            assert re.search(r"^\s*PARTIAL_WAKE_LOCK\s+'Parseh:transfer'", power, re.MULTILINE)
        while time.monotonic() - locked_at < 37:
            protected()
            time.sleep(2)
        before = partial(target, sha)
        assert 0 < before < size - 2 * MIB, (before, size)
        print(f"Locked for {time.monotonic() - locked_at:.1f}s. Forcing scheduler timeout at {before} bytes.", flush=True)
        response = target.adb("shell", "cmd", "jobscheduler", "timeout", *scheduled)
        until("Worker.onStopped received Android's timeout", lambda:
              any("reason=3, allowForegroundContinuation=true" in row for row in worker_events()), 15)
        committed = partial(target, sha)
        stopped_at = time.monotonic()
        assert before <= committed < size - MIB
        while len(host.chunks({sha})) < size // MIB:
            protected()
            assert time.monotonic() - stopped_at < 75, "transfer stalled after the worker stopped"
            time.sleep(1)
        until("same engine's transfer installed after worker stop", lambda: device_files(target, files) == files, 30)
        until("foreground and drawer cleared", lambda: not foreground_service(target) and not active_notification(target), 30)
        rows = host.chunks({sha})
        verify_offsets(rows, sha, size)
        check_files(target, files)
        events = worker_events()
        starts = sum("worker started" in row for row in events)
        assert starts >= 1, events
        assert rows[-1][0] > stopped_at and size - committed > MIB
        with apk.open("rb") as binary:
            digest = hashlib.file_digest(binary, "sha256").hexdigest()
        return {"apk_sha256": digest,
                "api": target.adb("shell", "getprop", "ro.build.version.sdk"), "eligible_engine_pid": pid,
                "job": scheduled, "timeout_response": response, "worker_events": events,
                "replacement_workers": starts - 1,
                "locked_seconds_at_timeout": round(stopped_at - locked_at, 1),
                "committed_at_stop": committed, "total_verified_bytes": size,
                "locked_seconds_after_worker_stop_at_last_chunk": round(rows[-1][0] - stopped_at, 1),
                "foreground_and_notification_removed": True, "wake_lock_before_and_after_timeout": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = check(args.serial, args.app)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
