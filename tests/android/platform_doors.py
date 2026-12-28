# SPDX-License-Identifier: GPL-3.0-or-later
"""System interactions on the disposable acceptance target, after the notification grant test."""
import json
import re
import time
import uuid

from bridge_acceptance import answer, find_control, launch, tap


def top_activity(target, name):
    lines = target.adb("shell", "dumpsys", "activity", "activities").splitlines()
    return any(("topResumedActivity=" in line or "mResumedActivity:" in line) and name in line for line in lines)


def press_back(target, activity):
    """Back, once `activity`'s own window has the keys: on top is not yet in focus, and a Back pressed before that goes
    nowhere (27 December 2026: 1 ms before the other app's window had registered for it)."""
    from acceptance import until
    until(f"{activity}'s window has the keys", lambda: any(
        "mCurrentFocus=" in line and activity in line
        for line in target.adb("shell", "dumpsys", "window", "displays").splitlines()))
    target.adb("shell", "input", "keyevent", "BACK")


def granted(target, permission):
    info = target.adb("shell", "dumpsys", "package", "io.parseh.app")
    return bool(re.search(re.escape("android.permission." + permission) + r": granted=true", info))


def native_video_fullscreen(target, page, video):
    from acceptance import APP, until

    def window_focus():
        windows = target.adb("shell", "dumpsys", "window", "displays")
        return next((line.strip() for line in windows.splitlines() if "mCurrentFocus=" in line), "")

    def native_views():
        dump = target.adb("shell", "dumpsys", "activity", APP + "/.MainActivity")
        web = re.search(r"(?m)^( *)android\.webkit\.WebView\{\S+ ([VI])", dump)
        if not web:
            return None, None
        # The shell attaches the custom view beside its WebView and makes the WebView invisible.
        sibling = re.search(r"(?m)^" + web[1] + r"([\w.$]+\{\S+) V", dump[web.end():])
        return web[2], sibling[1] if sibling else None

    def attached():
        visibility, custom_view = native_views()
        return visibility == "I" and custom_view

    page.goto(video)
    until("visible WebView before native fullscreen", lambda: native_views() == ("V", None))
    coords = page.js("""(() => {
        const button = document.createElement('button');
        button.textContent = 'Fullscreen video';
        button.style.cssText = 'position:fixed;left:20%;top:30%;z-index:2147483647';
        button.onclick = () => { button.remove(); document.querySelector('video').requestFullscreen(); };
        document.body.append(button);
        window.__nativeVideoTest = true;
        const r = button.getBoundingClientRect();
        return [(r.x + r.width/2)*devicePixelRatio, (r.y + r.height/2)*devicePixelRatio].map(Math.round);
    })()""")
    confirmed = target.adb("shell", "settings", "get", "secure", "immersive_mode_confirmations") == "confirmed"
    focused_since = None

    def ready_for_back():
        nonlocal focused_since, confirmed
        focus = window_focus()
        if "ImmersiveModeConfirmation" in focus:
            focused_since = None
            # SystemUI may dismiss the tutorial between the focus query and its accessibility dump.
            try:
                point = find_control(target, "Got it", timeout=2)
            except AssertionError:
                return False
            if "ImmersiveModeConfirmation" in window_focus():
                target.adb("shell", "input", "tap", *map(str, point))
                confirmed = True
            return False
        if APP not in focus or ".MainActivity" not in focus:
            focused_since = None
            return False
        if focused_since is None:
            focused_since = time.monotonic()
        # Android can give its delayed first-use tutorial input focus after the custom view appears.
        return time.monotonic() - focused_since >= (0.25 if confirmed else 2)

    target.adb("shell", "input", "tap", str(coords[0]), str(coords[1]))
    try:
        until("actual video entered DOM fullscreen",
              lambda: page.js("document.fullscreenElement === document.querySelector('video')"))
        until("Android attached the native fullscreen view", attached)
        until("Parseh's fullscreen window has input focus", ready_for_back)
        target.adb("shell", "input", "keyevent", "BACK")
        until("Android Back exited video fullscreen in the same document",
              lambda: page.js("window.__nativeVideoTest && !document.fullscreenElement && location.pathname") == video)
        until("native custom view detached and WebView visible", lambda: native_views() == ("V", None))
    except Exception as error:
        error.add_note(f"Android focus={window_focus()}, WebView/custom view={native_views()}, "
                       f"DOM={page.js('[location.pathname, document.fullscreenElement?.tagName]')}")
        raise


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
    press_back(target, ".ReturnActivity")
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
    press_back(target, "CaptureActivity")
    assert answer(page) is None
    print("PASS: QR camera opened and cancellation resolved to null", flush=True)
    # The page's file chooser opens only from a visible page: wait until Parseh is back in front of the scanner.
    until("WebView resumed after the scanner", lambda: top_activity(target, ".MainActivity") and
          page.js("!document.hidden"))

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
        native_video_fullscreen(target, page, video)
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
    old_origin = page.js("location.origin")
    page.js("window.__oldEngineDocument = " + json.dumps(token))
    old_engine = target.adb("shell", "pidof", "io.parseh.app:engine")
    activity_pid = target.pid()
    target.adb("shell", "run-as", "io.parseh.app", "kill", "-9", old_engine)
    def replacement_pid():
        pid = target.adb("shell", "pidof", "io.parseh.app:engine", check=False)
        return pid if pid and pid != old_engine else None
    new_engine = until("engine restarted", replacement_pid)
    page = target.page(stack)
    # The previous engine has gone. Require a fresh authenticated round trip,
    # including when the replacement reclaimed the port and kept the existing DOM.
    until("newly keyed API on the restored jobs page", lambda: page.js(
        "location.pathname === '/m/settings/jobs/' && !!window.ParsehPage && "
        "fetch('/__jobs/list', {cache:'no-store'}).then(async r => r.ok && (await r.json()).ok === true)"
        ".catch(() => false)"))
    if page.js("location.origin") == old_origin:
        assert page.js("window.__oldEngineDocument") == token, "same-origin reconnect discarded the live document"
    else:
        assert page.js("typeof window.__oldEngineDocument === 'undefined'"), "old document at a changed origin"
    assert target.pid() == activity_pid
    assert target.adb("shell", "pidof", "io.parseh.app:engine") == new_engine
    print("PASS: running activity recovered its keyed mobile page after the engine was reclaimed", flush=True)
    return page
