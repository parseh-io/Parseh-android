#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two installed debug builds on the same disposable API 36 emulator."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/android"))
from acceptance import APP, Target, until


def measure(serial, output, locked_seconds):
    target = Target(serial)
    shell = lambda *args: target.adb("shell", *args)
    if shell("getprop", "ro.kernel.qemu") != "1":
        raise ValueError("Choose a disposable Android emulator")
    out = {"serial": serial, "activity_to_page_ms": {}, "idle_pss_kib": {}}
    output.parent.mkdir(parents=True, exist_ok=True)
    if locked_seconds < 65:
        raise ValueError("Allow at least 65 seconds for the idle grace to expire")

    def page_time(case):
        # Both event-log and Chromium wall clocks come from the same emulator.
        with ExitStack() as stack:
            page = target.page(stack)
            js = """(async () => !!window.ParsehPage && !document.hidden &&
                       (await fetch('/__jobs/list')).ok && Date.now())().catch(() => false)"""
            def presented():
                hierarchy = shell("dumpsys", "activity", APP + "/.MainActivity")
                if not re.search(r"android.webkit.WebView\{\w+ V", hierarchy):
                    return False
                if not re.search(r"android.widget.LinearLayout\{\w+ G\S* .*\}\s+android.widget.ProgressBar", hierarchy):
                    return False
                return page.js(js)
            end = until("visible, interactive page with the native splash hidden", presented)
        starts = target.adb("logcat", "-d", "-b", "events", "-v", "epoch", "-s", "wm_on_start_called")
        calls = [row.split() for row in starts.splitlines() if APP + ".MainActivity," in row]
        last = calls[-1]
        start = float(last[0]) * 1000 - int(re.search(r",(\d+)\]$", last[-1]).group(1))
        out["activity_to_page_ms"][case] = round(end - start)
        print(case, out["activity_to_page_ms"][case], flush=True)

    def memory():
        result = {APP: 0, APP + ":engine": 0, "renderer_and_other_attributed": 0}
        dump = shell("dumpsys", "meminfo", "--package", APP)
        for process in dump.split("** MEMINFO in pid ")[1:]:
            name = re.search(r"^\d+ \[([^\]]+)\]", process)[1]
            size = int(re.search(r"TOTAL PSS:\s*(\d+)", process)[1])
            result[name if name in result else "renderer_and_other_attributed"] += size
        result["total"] = sum(result.values())
        return result

    def wake():
        shell("input", "keyevent", "KEYCODE_WAKEUP")
        shell("wm", "dismiss-keyguard")

    display_timeout = shell("settings", "get", "system", "screen_off_timeout")
    wake()
    shell("settings", "put", "system", "screen_off_timeout", "600000")
    shell("dumpsys", "battery", "unplug")
    try:
        target.open()
        with ExitStack() as stack:
            initial = target.page(stack)
            out["version"] = initial.js("ParsehApp.version()")
        for i in range(3):
            shell("am", "force-stop", APP)
            target.open()
            page_time(f"cold-{i + 1}")
            shell("input", "keyevent", "KEYCODE_SLEEP")
            time.sleep(6)
            wake()
            page_time(f"warm-{i + 1}")
        time.sleep(3)
        out["idle_pss_kib"]["visible"] = memory()
        shell("dumpsys", "batterystats", "--reset")
        shell("input", "keyevent", "KEYCODE_SLEEP")
        locked = time.monotonic()
        time.sleep(8)
        out["idle_pss_kib"]["locked-8s"] = memory()
        time.sleep(max(0, 65 - (time.monotonic() - locked)))
        out["idle_pss_kib"]["locked-65s"] = memory()
        time.sleep(max(0, locked_seconds - (time.monotonic() - locked)))
        battery = shell("dumpsys", "batterystats", "--charged", APP)
        output.with_suffix(".batterystats.txt").write_text(battery)
        out["locked_seconds"] = locked_seconds
        out["battery_level"] = re.search(r"level: (\d+)", shell("dumpsys", "battery"))[1]
        uid = re.search(r"uid:(\d+)", shell("pm", "list", "packages", "-U", APP))[1]
        out["uid"] = uid
        estimate = re.search(rf"^  UID u0a{int(uid) - 10000}: ([\d.]+)", battery, flags=re.M)
        out["estimated_uid_mah"] = float(estimate[1]) if estimate else None
        out["transfer_wake_lock_at_end"] = bool(re.search(r"PARTIAL_WAKE_LOCK.*Parseh:transfer",
                                                          shell("dumpsys", "power")))
        wake()
        page_time("after-idle-grace")
    finally:
        shell("dumpsys", "battery", "reset")
        if display_timeout == "null":
            shell("settings", "delete", "system", "screen_off_timeout")
        else:
            shell("settings", "put", "system", "screen_off_timeout", display_timeout)
        output.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--locked-seconds", type=int, default=65)
    args = p.parse_args()
    measure(args.serial, args.output, args.locked_seconds)
