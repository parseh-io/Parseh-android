#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Chinese's word models removed and got again on the device (Parseh a0.8.3: "Remove" is the app's only, S1).

The APK carries the pkuseg word model and installs it once in private storage (runtime/android_models.py). Parseh's
Reading help on the device offers its Remove; this checks, with real Android touches on a disposable emulator with
internet access, that the Remove takes the files away, that a cold start of the app does not put them back behind
the person's back, that the row then offers Get, and that Get brings them back.

    tests/android/word_models_device.py --serial emulator-5560 --app app/build/outputs/apk/debug/app-debug.apk
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import time

from acceptance import APP, Target, until
from translator_device import screen_tap, sheet

ROW = '[data-lang-card="zh"] [data-item="words:zh"]'


def open_chinese(page):
    page.goto("/m/settings/reading/")
    until("the Chinese card", lambda: page.js("!!document.querySelector('#as-reading [data-lang-card=\"zh\"]')"), 60)
    page.js("""(() => { const oth = document.querySelector('[data-other]'); if (oth) oth.open = true;
        document.querySelector('[data-lang-card="zh"]').open = true; return true; })()""")
    until("the word models' row", lambda: page.js(f"!!document.querySelector({json.dumps(ROW)})"), 30)
    time.sleep(1)
    return page.js(f"""(() => {{ const li = document.querySelector({json.dumps(ROW)});
        return {{text: li.textContent.replace(/\\s+/g, ' ').trim(), get: !!li.querySelector('[data-get]'),
                 drop: !!li.querySelector('[data-drop]')}}; }})()""")


def press(target, page, pattern):
    """A button of the open dialog or sheet, by its words."""
    found = until("the dialog's " + pattern, lambda: page.js(f"""(() => {{ const re = new RegExp({json.dumps(pattern)});
        const b = [...document.querySelectorAll('dialog[open] button, .dk-sheet.dk-in button, [role=dialog] button')]
          .find(b => b.getClientRects().length && re.test(b.textContent.trim()));
        if (!b) return false; b.setAttribute('data-t', '1'); return true; }})()"""), 20)
    assert found
    screen_tap(target, page, "[data-t]")
    page.js("document.querySelectorAll('[data-t]').forEach(b => b.removeAttribute('data-t')); true")


def model_files(target):
    return target.adb("shell", "run-as", APP, "sh", "-c",
                      "'ls no_backup/pkuseg-*/ no_backup/pkuseg-*/spacy_ontonotes 2>&1'", check=False)


def run():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True, help="debug APK built with the Android wheels")
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    target.adb("install", "-t", str(args.app))
    with ExitStack() as stack:
        stack.callback(target.adb, "uninstall", APP, check=False)
        target.open()
        page = target.page(stack)
        before = model_files(target)
        assert "features.msgpack" in before and "spacy_ontonotes.zip" in before, ("the APK's word model", before)
        row = open_chinese(page)
        assert row["drop"], row
        print("Before:", row["text"], flush=True)
        screen_tap(target, page, ROW + " [data-drop]")
        print("Dialog:", page.js("(document.querySelector('dialog[open], .dk-sheet.dk-in, [role=dialog]') || {})"
                                 ".textContent?.replace(/\\s+/g, ' ').trim()"), flush=True)
        press(target, page, "^Remove$")
        until("the files gone", lambda: "features.msgpack" not in model_files(target), 30)
        row = open_chinese(page)
        assert row["get"] and not row["drop"], row
        print("Removed:", row["text"], flush=True)

        # A cold start: the app's own setup must not put the APK's copy back.
        target.adb("shell", "am", "force-stop", APP)
        target.open()
        page = target.page(stack)
        assert "features.msgpack" not in model_files(target), model_files(target)
        row = open_chinese(page)
        assert row["get"] and not row["drop"], row
        print("After a cold start, still removed:", row["text"], flush=True)

        # Get brings them back.
        screen_tap(target, page, ROW + " [data-get]")
        print("Sheet:", sheet(page), flush=True)
        press(target, page, "^Get")
        until("the files back", lambda: "features.msgpack" in model_files(target), 600)
        row = until("the row with Remove", lambda: (lambda r: r["drop"] and r)(open_chinese(page)), 120)
        print("Got again:", row["text"], flush=True)
        print("PASS: Chinese's word models removed, kept removed, got again", flush=True)


if __name__ == "__main__":
    run()
