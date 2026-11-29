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


def measure(serial, output):
    target = Target(serial)
    shell = lambda *args: target.adb("shell", *args)
    if shell("getprop", "ro.kernel.qemu") != "1":
        raise ValueError("Choose a disposable Android emulator")
    out = {"serial": serial, "activity_to_page_ms": {}, "idle_pss_kib": {}}
    output.parent.mkdir(parents=True, exist_ok=True)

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
        result = {}
        for process in (APP, APP + ":engine"):
            pid = target.adb("shell", "pidof", process, check=False)
            match = re.search(r"TOTAL PSS:\s*(\d+)", shell("dumpsys", "meminfo", pid)) if pid else None
            result[process] = int(match[1]) if match else 0
        return result

    def wake():
        shell("input", "keyevent", "KEYCODE_WAKEUP")
        shell("wm", "dismiss-keyguard")

    display_timeout = shell("settings", "get", "system", "screen_off_timeout")
    wake()
    shell("settings", "put", "system", "screen_off_timeout", "600000")
    shell("dumpsys", "battery", "unplug")
    try:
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
        battery = shell("dumpsys", "batterystats", "--charged", APP)
        output.with_suffix(".batterystats.txt").write_text(battery)
        out["battery_level"] = re.search(r"level: (\d+)", shell("dumpsys", "battery"))[1]
        uid = re.search(r"uid:(\d+)", shell("pm", "list", "packages", "-U", APP))[1]
        out["uid"] = uid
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
    args = p.parse_args()
    measure(args.serial, args.output)
