#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parseh a0.8.3's take bar on the device: what stays on a paired computer is taken with a real touch.

A temporary computer is unpacked from the APK's own payload and paired. The device holds what it chooses, so a
document made on the computer stays there. The studio door must show the take bar over its list and the computer's
card with Take. One real touch on Take and the sheet's Take must bring the document onto the device, and the bar of
Settings -> What this device holds must be there too.

    tests/android/take_bar_device.py --serial emulator-5560 --app app/build/outputs/apk/debug/app-debug.apk
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import time

from acceptance import APP, Target, document, pair_partner, start_partner, until
from translator_device import screen_tap, sheet

TITLE = "Only on the computer"


def run():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True)
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    target.adb("install", "-t", str(args.app))
    with ExitStack() as stack, tempfile.TemporaryDirectory(prefix="takebar-") as tmp:
        stack.callback(target.adb, "uninstall", APP, check=False)
        target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
        target.open()
        page = target.page(stack)
        port, computer = start_partner(stack, args.app.resolve(), Path(tmp))
        doc = document(computer, TITLE)
        peer = pair_partner(target, page, stack, port, computer)
        # pair_partner answers Everything; a device that chooses keeps the computer's own things on the computer
        holding = page.api("/m/holds/api/mode", {"mode": "chosen"})["holding"]
        assert holding["mode"] == "chosen", holding
        page.api("/settings/api/devices/sync-now", {"partner": peer})
        until("the sync's end", lambda: (page.api("/settings/api/devices/overview", {})["status"]["partners"]
                                         .get(peer, {}).get("state") == "idle"), 120)
        assert not page.js(f"fetch('/studio/api/docs/{doc}').then(r => r.ok)"), "the document came without a Take"

        page.goto("/studio/")
        until("the take bar", lambda: page.js("!!document.querySelector('.tb-bar')"), 60)
        bar = page.js("document.querySelector('.tb-bar').textContent.replace(/\\s+/g, ' ').trim()")
        print("Studio's take bar:", bar, flush=True)
        card = f'.app-else[data-owner*="{doc}"]'
        if not page.js(f"!!document.querySelector({json.dumps(card)})"):
            # the bar's filter On <computer> lists what the computer has
            page.js("""(() => { const b = [...document.querySelectorAll('.tb-where')].find(b => /^On /.test(b.textContent.trim()));
                if (b) b.setAttribute('data-t', '1'); return !!b; })()""")
            screen_tap(target, page, "[data-t]")
            page.js("document.querySelectorAll('[data-t]').forEach(b => b.removeAttribute('data-t')); true")
        until("the computer's card", lambda: page.js(f"!!document.querySelector({json.dumps(card)} + ' .ah-fetch')"), 60)
        time.sleep(2)
        print("Studio's take bar with the card drawn:", page.js(
            "document.querySelector('.tb-bar').textContent.replace(/\\s+/g, ' ').trim()"), flush=True)
        print("Card:", page.js(f"document.querySelector({json.dumps(card)}).textContent.replace(/\\s+/g, ' ').trim()"),
              flush=True)
        screen_tap(target, page, card + " .ah-fetch")
        until("the Take sheet", lambda: page.js("!!document.querySelector('.dk-sheet.dk-in button')"), 20)
        print("Sheet:", sheet(page), flush=True)
        page.js("""(() => { const b = [...document.querySelectorAll('.dk-sheet.dk-in button')]
            .filter(b => /^Take/.test(b.textContent.trim())).pop(); b.setAttribute('data-t', '1'); return true; })()""")
        screen_tap(target, page, ".dk-sheet.dk-in [data-t]")
        until("the document on the device", lambda: page.js(f"fetch('/studio/api/docs/{doc}').then(r => r.ok)"), 150)
        print("Taken: the document is on the device", flush=True)

        page.goto("/m/settings/holds/")
        until("the bar on What this device holds", lambda: page.js("!!document.querySelector('.tb-bar')"), 60)
        print("What this device holds:", page.js(
            "document.querySelector('.tb-bar').textContent.replace(/\\s+/g, ' ').trim()"), flush=True)
        print("PASS: the take bar took a computer's document with a real touch", flush=True)


if __name__ == "__main__":
    run()
