#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Android's dataSync time limit on a fresh, disposable API 35+ emulator.

Put adb and ffmpeg on PATH. Install the Android acceptance runner's Python dependencies.
From the repository root, with the debug APK built, run:

    python3 diagnostics/screen-lock/timeout.py --serial emulator-5564 \
        --app app/build/outputs/apk/debug/app-debug.apk --output build/screen-lock/timeout.json

Use a separate emulator: Android can remember an exhausted budget after the setting is restored.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/android"))
from acceptance import APP, Target, pair_partner, start_partner, until
from locked_sync import (Computer, MIB, active_notification, asleep, device_files, engine,
                         foreground_service, partial, sleep_screen, verify_offsets, wake)


def check(serial, apk):
    target = Target(serial)
    def shell(*args):
        return target.adb("shell", *args)

    until("dedicated emulator to finish booting",
          lambda: target.adb("shell", "getprop", "sys.boot_completed", check=False) == "1", 150)
    api_level = int(shell("getprop", "ro.build.version.sdk"))
    if api_level < 35 or shell("getprop", "ro.kernel.qemu") != "1":
        raise ValueError("Select a disposable API 35+ emulator")
    if f"package:{APP}" in shell("pm", "list", "packages", APP).splitlines():
        raise ValueError("Select a fresh emulator with Parseh uninstalled")

    key = "data_sync_fgs_timeout_duration"
    with ExitStack() as stack:
        target.adb("install", "-t", str(apk))
        stack.callback(target.adb, "uninstall", APP, check=False)
        original = shell("device_config", "get", "activity_manager", key)
        if original == "null":
            stack.callback(shell, "device_config", "delete", "activity_manager", key)
        else:
            stack.callback(shell, "device_config", "put", "activity_manager", key, original)
        shell("device_config", "put", "activity_manager", key, "45000")
        assert shell("device_config", "get", "activity_manager", key) == "45000"
        wake(target)
        shell("pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
        target.open()
        page = target.page(stack)

        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parseh-data-sync-timeout-")))
        computer = Computer(folder)
        port, api = start_partner(stack, apk, folder, computer.prepare, ROOT / "tests/android/paced_computer.py")
        page.api("/m/holds/api/light", {"kinds": {"video": False}})
        size = 36 * MIB
        files, digest = computer.seed("film", "android-timeout", size, 3)
        peer = pair_partner(target, page, stack, port, api)
        page.api("/settings/api/devices/sync-now", {"partner": peer})
        until("first complete chunk", lambda: partial(target, digest) > 0, 150)
        until("dataSync foreground service and its card", lambda:
              foreground_service(target) and active_notification(target))
        pid = engine(target)
        tag = "timeout-" + str(time.monotonic_ns())
        shell("log", "-t", "ParsehTimeoutTest", tag)
        sleep_screen(target)
        stack.callback(wake, target)
        locked = time.monotonic()
        until("Android removed foreground state and card", lambda:
              not foreground_service(target) and not active_notification(target), 90)
        elapsed = round(time.monotonic() - locked, 1)
        until("timed-out engine released", lambda: engine(target) != pid, 15)
        cut = partial(target, digest)
        assert asleep(target) and 0 < cut < size, (cut, size)

        log = target.adb("logcat", "-d", "-s", "ParsehTimeoutTest:I", "ActivityManager:I", "AndroidRuntime:E")
        assert tag in log
        log = log.split(tag, 1)[1]
        timeout = next((line for line in log.splitlines() if APP + "/.EngineService" in line and
                        "FGS (dataSync) timed out" in line), None)
        assert timeout, "The system did not report a dataSync timeout"
        assert "did not stop within its timeout" not in log and "ANR in " + APP not in log
        # The prior reply may have been on its way when Android stopped the receiver.
        # No offset whose bytes had already been committed may be fetched again.
        computer.pace({digest: 0.8})
        wake(target)
        target.open()
        target.page(stack)
        until("ongoing notification during the resumed active transfer", lambda: active_notification(target), 10)
        resumed_foreground = foreground_service(target)
        until("reopen resumed the film with matching contents", lambda: device_files(target, files) == files, 120)
        until("resumed transfer card removed at idle", lambda: not active_notification(target))
        assert engine(target) and engine(target) != pid
        verify_offsets(computer.chunks({digest}), digest, size, cut)
        with apk.open("rb") as archive:
            apk_sha = hashlib.file_digest(archive, "sha256").hexdigest()
        return dict(api_level=api_level, apk_sha256=apk_sha, configured_budget_ms=45_000,
                    seconds_from_lock_to_removal=elapsed, committed_before_timeout_bytes=cut,
                    verified_bytes=size, no_committed_offset_replayed=True,
                    resumed_with_foreground_service=resumed_foreground, system_event=timeout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(check(args.serial, args.app.resolve()), indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result)
    print(result, end="")
