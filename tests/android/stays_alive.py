# SPDX-License-Identifier: GPL-3.0-or-later
"""Parseh stays where it was: in recent apps, after Android kills its processes, and after a renderer crash.
Also the bridge's clipboard, share-as-file and notification request. Needs a userdebug emulator (su)."""
import json
import re
import time

from acceptance import APP, until
from bridge_acceptance import find_control, tap, ui_tree

ENGINE = APP + ":engine"
# The tablet's settings rewrite their own path, so a shelf stands for "the page the person was on".
PAGE = "/m/books/"


def su(target, *command):
    return target.adb("shell", "su", "0", *command, check=False)


def pid(target, name):
    return target.adb("shell", "pidof", name, check=False)


def renderer(target):
    """The pid of the WebView renderer that serves Parseh's page (other apps have their own)."""
    services = target.adb("shell", "dumpsys", "activity", "services", APP)
    match = re.search(r"SandboxedProcessService\d+:\d+.*?app=ProcessRecord\{\w+ (\d+):", services, re.S)
    return match[1] if match else None


def kept(target):
    services = target.adb("shell", "dumpsys", "activity", "services", APP)
    record = services.split(APP + "/.EngineService", 1)
    return len(record) == 2 and "isForeground=true" in record[1].split("ServiceRecord{", 1)[0] \
        and "channel=parseh-ready" in record[1].split("ServiceRecord{", 1)[0]


def splash_shown(target):
    return "Showing startup splash" in target.adb("logcat", "-d", "-s", "ParsehActivity:I", check=False)


def away(target, seconds):
    """The person switches to another app (Settings stands in for the chatbot) and stays there."""
    target.adb("shell", "am", "start", "-W", "-a", "android.settings.SETTINGS")
    time.sleep(seconds)


def come_back(target, stack):
    target.adb("logcat", "-c")
    target.open()
    return target.page(stack)


def close_from_card(target):
    """Tap the card's Close Parseh. On a phone held sideways the shade can clip the card's buttons: scroll it and
    look again. The shade is closed afterwards in any case, so that the next check's Back reaches Parseh."""
    try:
        for attempt in range(4):
            target.adb("shell", "cmd", "statusbar", "expand-notifications")
            try:
                x, y = map(str, find_control(target, "Close Parseh", timeout=6))
            except AssertionError:
                if attempt == 3:
                    raise
                size = re.findall(r"(\d+)x(\d+)", target.adb("shell", "wm", "size"))[-1]
                width, height = int(size[0]), int(size[1])
                # The rotation the test chose swaps the logical width and height of the screen.
                if target.adb("shell", "settings", "get", "system", "user_rotation") in ("1", "3"):
                    width, height = height, width
                middle = str(width // 2)
                target.adb("shell", "input", "swipe", middle, str(height * 3 // 4), middle, str(height // 2), "600")
                continue
            target.adb("shell", "input", "tap", x, y)
            return
    finally:
        target.adb("shell", "cmd", "statusbar", "collapse")


def remove_from_recents(target):
    """Out of recent apps by the task's id, which Android records as a swipe does ("remove task"): a swipe on the
    recent-apps screen takes whichever card is in the middle, and on the tablet it missed."""
    from acceptance import leave_recents
    leave_recents(target)


def run(target, page, stack, away_minutes=10):
    # The card is hidden until notifications are allowed; part 6 below covers refusing them.
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    # Each return to the app posts the card again, so a permission given later shows it.
    away(target, 1)
    page = come_back(target, stack)
    until("Parseh kept in a quiet foreground service", lambda: kept(target))
    # Work at the start (Parseh's tidying, a sync) has its own card first; the ready card follows it.
    def ready_card():
        notification = target.adb("shell", "dumpsys", "notification", "--noredact")
        return "Parseh is ready" in notification and "Close Parseh" in notification
    until("the ready card", ready_card, 90)

    # 1. Another app for a while, then back: the same document, no reload, no splash.
    page.goto(PAGE)
    page.js("window.__parsehKept = 'still here'; true")
    engine, activity = pid(target, ENGINE), pid(target, APP)
    away(target, away_minutes * 60)
    assert pid(target, ENGINE) == engine, "the engine was stopped while Parseh was in recent apps"
    assert pid(target, APP) == activity, "the page's process was stopped while Parseh was in recent apps"
    assert kept(target)
    page = come_back(target, stack)
    where = page.js("[location.pathname, window.__parsehKept || null]")
    assert where == [PAGE, "still here"], "the page was reloaded or moved: " + repr(where)
    assert not splash_shown(target), "the splash was shown although the engine was alive"

    # 2. Android kills the page's process in the background: the same page comes back, no splash.
    away(target, 2)
    su(target, "kill", "-9", activity)
    until("the page's process to stop", lambda: pid(target, APP) != activity)
    page = come_back(target, stack)
    until("the same page after the page's process was killed", lambda: page.js("location.pathname") == PAGE)
    assert pid(target, ENGINE) == engine, "the engine did not survive the page's process"
    assert not splash_shown(target), "the splash was shown although the engine was alive"

    # 3. The renderer crashes while Parseh is on screen: the app stays, the same page is reloaded.
    activity = pid(target, APP)
    old = until("the page's renderer", lambda: renderer(target))
    su(target, "kill", "-9", old)
    until("a new renderer", lambda: renderer(target) not in (None, old), 60)
    assert pid(target, APP) == activity, "the app went down with its renderer"
    page = target.page(stack)
    until("the same page after the renderer crash", lambda: page.js("location.pathname") == PAGE)

    # 4. Both processes killed while away: Parseh starts again on the same page.
    away(target, 2)
    su(target, "kill", "-9", pid(target, APP), pid(target, ENGINE))
    until("both processes to stop", lambda: not pid(target, ENGINE))
    page = come_back(target, stack)
    until("the same page after both processes were killed", lambda: page.js("location.pathname") == PAGE, 120)

    # 5. The bridge: a long text through the system clipboard and back.
    text = json.dumps("".join(f"{n:05d} caption line ✓ متن\n" for n in range(12000)))
    assert page.js(f"ParsehApp.copyText({text})") is True
    assert page.js(f"ParsehApp.pasteText().then(t => t === {text})") is True, "the clipboard cut the text"
    # The prompt as a file, handed to Android's share sheet with its message.
    page.js("window.__shared = ParsehApp.shareFile('parseh-prompt-test.md', 'text/markdown', "
            "'# Prompt\\n' + 'x'.repeat(300000), 'Follow the instructions in the attached file'); true")
    until("Android's share sheet", lambda: "ChooserActivity" in target.adb(
        "shell", "dumpsys", "activity", "activities") and "topResumedActivity" in target.adb(
        "shell", "dumpsys", "activity", "activities"))
    target.adb("shell", "input", "keyevent", "KEYCODE_BACK")
    target.open()
    page = target.page(stack)

    # 6. Notifications refused, then wanted by the page: its sentence, then Android's question.
    target.adb("shell", "pm", "revoke", APP, "android.permission.POST_NOTIFICATIONS")
    target.adb("shell", "pm", "clear-permission-flags", APP, "android.permission.POST_NOTIFICATIONS",
               "user-set", "user-fixed", check=False)
    page = come_back(target, stack)
    sentence = "Parseh shows each sync with your computer here, with its progress."
    page.js("window.__allowed = null; ParsehApp && dispatchEvent(new CustomEvent('parseh:wants-notifications', "
            f"{{detail: {{why: {json.dumps(sentence)}}}}})); true")
    find_control(target, sentence)
    tap(target, "Continue")
    tap(target, "Allow")
    until("notifications allowed", lambda: "android.permission.POST_NOTIFICATIONS: granted=true" in target.adb(
        "shell", "dumpsys", "package", APP))

    # 7. Swiped away from recent apps: the card and the engine end.
    remove_from_recents(target)
    until("the engine to end with the task", lambda: not pid(target, ENGINE), 30)
    assert "Parseh is ready" not in target.adb("shell", "dumpsys", "notification", "--noredact")

    # 8. Closed from the card: the same.
    target.open()
    page = target.page(stack)
    # Coming back, the page asks the computer for a sync, and the card shows it for a moment: a tap then lands on
    # a card that is changing. Wait for the ready card to stay for five seconds in a row.
    end, calm = time.monotonic() + 120, 0
    while calm < 5:
        calm = calm + 1 if kept(target) else 0
        assert time.monotonic() < end, "Parseh was not kept again with its ready card"
        time.sleep(1)
    close_from_card(target)
    until("the engine to end from the card", lambda: not pid(target, ENGINE), 30)
    assert "io.parseh.app/.MainActivity" not in target.adb("shell", "dumpsys", "activity", "recents"), \
        "the task stayed in recent apps after Close"
    # The release check holds each suite to its PASS lines (tests/android/expected-passes.json): say it ran whole.
    print("PASS: kept alive away, through killed processes and a renderer crash, and ended from recents and the card",
          flush=True)
