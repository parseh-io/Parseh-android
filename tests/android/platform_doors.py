# SPDX-License-Identifier: GPL-3.0-or-later
"""System interactions on the disposable acceptance target, after the notification grant test."""
import json
import re
import uuid

from bridge_acceptance import answer, find_control, launch, tap


def top_activity(target, name):
    lines = target.adb("shell", "dumpsys", "activity", "activities").splitlines()
    return any(("topResumedActivity=" in line or "mResumedActivity:" in line) and name in line for line in lines)


def granted(target, permission):
    info = target.adb("shell", "dumpsys", "package", "io.parseh.app")
    return bool(re.search(re.escape("android.permission." + permission) + r": granted=true", info))


def run(target, page, stack):
    from acceptance import orient, until
    until("trusted mobile page", lambda: page.js("location.origin.startsWith('http://127.0.0.1:') && !!window.ParsehPage"))
    token = "doors-" + uuid.uuid4().hex[:7]
    path = "/later/"
    page.api("/__later/receive", {
        "format": "parseh-later", "version": 1,
        "source": {"id": "org.example.parsehsender", "name": "Example Reader"},
        "entries": [{"key": token, "lang": "en", "text": token, "link": "exreader://item/" + token}],
    })
    page.goto(path)
    selector = json.dumps('a[href="exreader://item/' + token + '"]')
    until("Review later's return link", lambda: page.js("!!document.querySelector(" + selector + ")"))
    page.js("document.querySelector(" + selector + ").click()")
    until("custom-scheme ACTION_VIEW at Example Reader", lambda: top_activity(target, ".ReturnActivity"))
    tap_info = target.adb("shell", "dumpsys", "activity", "activities")
    assert "exreader://item/" + token in tap_info
    target.adb("shell", "input", "keyevent", "BACK")
    until("return from reader", lambda: top_activity(target, ".MainActivity"))
    until("WebView resumed", lambda: page.js("!document.hidden"))
    print("PASS: Review later Open in Example Reader opened the custom-scheme activity", flush=True)

    page.goto("/m/docs/add/")
    had_mic = granted(target, "RECORD_AUDIO")
    launch(page, """(async () => {
        const stream = await navigator.mediaDevices.getUserMedia({audio: true});
        const rec = new MediaRecorder(stream);
        const chunks = [];
        try {
            return await new Promise((resolve, reject) => {
                const deadline = setTimeout(() => rec.stop(), 18000);
                rec.ondataavailable = e => {
                    chunks.push(e.data);
                    if (e.data.size && rec.state === 'recording') rec.stop();
                };
                rec.onstop = () => {
                    clearTimeout(deadline);
                    resolve(new Blob(chunks).size);
                };
                rec.onerror = e => reject(e.error || Error('Recording failed'));
                rec.start(300);
            });
        } finally { stream.getTracks().forEach(t => t.stop()); }
    })()""")
    if not had_mic:
        tap(target, "While using the app")
    recorded = answer(page)
    assert recorded > 0, recorded
    print("PASS: Android microphone permission and WebView MediaRecorder returned", recorded, "bytes", flush=True)

    had_camera = granted(target, "CAMERA")
    launch(page, "ParsehApp.scanCode()")
    if not had_camera:
        tap(target, "While using the app")
    until("pairing camera activity", lambda: top_activity(target, "CaptureActivity"))
    target.adb("shell", "input", "keyevent", "BACK")
    assert answer(page) is None
    print("PASS: QR camera opened and cancellation resolved to null", flush=True)

    # Android's camera app writes the picture through a temporary FileProvider URI.
    launch(page, "ParsehApp.pickFile('image/*', false, 'environment').then(async ([f]) => "
                 "({size:f.size, signature:Array.from(new Uint8Array(await f.slice(0,3).arrayBuffer()))}))")
    find_control(target, "Shutter")
    target.adb("shell", "input", "keyevent", "KEYCODE_CAMERA")
    tap(target, "Done")
    photo = answer(page)
    assert photo["size"] > 1000 and photo["signature"] == [255, 216, 255], photo
    print("PASS: emulated system camera returned a readable JPEG to the file chooser", flush=True)

    old = target.adb("shell", "settings", "get", "system", "user_rotation")
    target.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
    orient(target, landscape=True)
    try:
        until("landscape WebView", lambda: page.js("innerWidth>innerHeight"))
        page.goto("/m/videos/")
        video = page.js("""[...document.querySelectorAll('a[href^="/youtube/v/"]')]
            .find(link => link.textContent.includes('-film'))?.getAttribute('href')""")
        assert video, "imported local film missing from the shelf"
        page.goto(video)
        control = until("visible Parseh fullscreen control", lambda: page.js("""(() => {
            const r = document.querySelector('button.m-vfull')?.getBoundingClientRect();
            return r?.width && r.height ? [Math.round((r.x + r.width/2)*devicePixelRatio),
                Math.round((r.y + r.height/2)*devicePixelRatio)] : null;
        })()"""))
        target.adb("shell", "input", "tap", str(control[0]), str(control[1]))
        until("Parseh video and subtitles on the whole screen", lambda: page.js(
            "document.documentElement.classList.contains('m-vfullon') && "
            "document.querySelector('button.m-vfull')?.getAttribute('aria-pressed') === 'true'"))
        target.adb("shell", "input", "keyevent", "BACK")
        until("Android back left Parseh's fullscreen player", lambda: page.js(
            "!document.documentElement.classList.contains('m-vfullon')"))
        print("PASS: Android tap expanded the real player and back closed it", flush=True)
        # The upstream player skips the native request when Android already owns the screen.
        page.js("document.documentElement.requestFullscreen()")
        until("native WebView custom fullscreen", lambda: page.js("document.fullscreenElement===document.documentElement"))
        target.adb("shell", "input", "keyevent", "BACK")
        until("Android back exited fullscreen", lambda: page.js("!document.fullscreenElement"))
    finally:
        target.adb("shell", "settings", "put", "system", "user_rotation", old if old.isdigit() else "0")
    print("PASS: native custom fullscreen and Android back", flush=True)

    page.goto("/m/settings/")
    def native_icons(dark_icons):
        dump = target.adb("shell", "dumpsys", "window", "windows")
        window = re.search(r"  Window #\d+ Window\{[^}]*io\.parseh\.app/[^}]*MainActivity\}:([\s\S]*?)(?:\n  Window #|\Z)", dump)
        if not window:
            return False
        details = window.group(1).split("mActivityRecord=")[0]
        return all((kind in details) == dark_icons for kind in ("LIGHT_STATUS_BARS", "LIGHT_NAVIGATION_BARS"))
    for theme, dark_icons in [("light", True), ("dark", False), ("sepia", True)]:
        page.js("Parseh.theme.set(" + json.dumps(theme) + ")")
        until("system icons in " + theme, lambda: native_icons(dark_icons))
    page.js("Parseh.theme.set('auto')")
    print("PASS: light, dark and sepia theme changes kept both system icon sets readable", flush=True)

    from acceptance import document
    doc = document(page.api, "Keyboard " + token)
    edit = "/studio/doc/" + doc + "/edit"
    page.goto(edit)
    until("editor input", lambda: page.js("!!document.querySelector('#src')"))
    target.adb("shell", "settings", "put", "secure", "show_ime_with_hard_keyboard", "1")
    initial = page.js("innerHeight")
    x, y = page.js("(() => {const r=document.querySelector('#src').getBoundingClientRect(); "
                   "return [Math.round((r.x+12)*devicePixelRatio),Math.round((r.y+12)*devicePixelRatio)]})()")
    target.adb("shell", "input", "tap", str(x), str(y))
    until("WebView viewport resized for keyboard", lambda: page.js("innerHeight") < initial - 60)
    assert page.js("parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--app-inset-top'))>=0")
    target.adb("shell", "input", "keyevent", "BACK")
    until("viewport recovered after keyboard", lambda: page.js("innerHeight") >= initial - 10)
    print("PASS: editor viewport shrank with the IME and expanded on back", flush=True)

    page.goto("/m/settings/")
    if granted(target, "POST_NOTIFICATIONS") or int(target.adb("shell", "getprop", "ro.build.version.sdk")) < 33:
        shown = page.js("ParsehApp.notify(" + json.dumps(token) + ", 'Completed tablet task', '/later/')")
        assert shown["shown"]
        target.adb("shell", "input", "keyevent", "HOME")
        target.adb("shell", "cmd", "statusbar", "expand-notifications")
        tap(target, token)
        until("notification tap opened app", lambda: top_activity(target, ".MainActivity"))
        page = target.page(stack)
        until("notification destination", lambda: page.js("location.pathname") == "/later/")
        print("PASS: tapping the Android notification opened its precise mobile destination", flush=True)
    else:
        assert not page.js("ParsehApp.notify('Test','Waiting for permission','/later/')")["shown"]
    # Android can reclaim :engine while an Activity and its draft remain on screen.
    page.goto("/m/settings/jobs/")
    page.js("window.__oldEngineDocument = true")
    old_engine = target.adb("shell", "pidof", "io.parseh.app:engine")
    activity_pid = target.pid()
    target.adb("shell", "run-as", "io.parseh.app", "kill", "-9", old_engine)
    until("engine restarted", lambda: (pid := target.adb("shell", "pidof", "io.parseh.app:engine", check=False))
          and pid != old_engine)
    page = target.page(stack)
    until("same page reloaded after the engine died", lambda: page.js(
        "!window.__oldEngineDocument && !!window.ParsehPage && location.pathname === '/m/settings/jobs/'"))
    assert page.api("/__jobs/list")["ok"] and target.pid() == activity_pid
    print("PASS: running activity recovered its keyed mobile page after the engine was reclaimed", flush=True)
    return page
