#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The video door's YouTube player in the shell's own WebView, on a disposable emulator with internet access.

Installs the debug APK, files a test video in the app's own tree (run-as), opens it in the real door, and checks
through the debug WebViews' DevTools and real Android touches:
the door uses the shell's player (no YouTube frame in Parseh's page, the box see-through), requests for the app's
ID are answered inside the app, the player WebView cannot leave its page and has none of AndroidBridge's abilities,
YouTube's own frame never sees the player's channel, nothing plays before a touch, a tap on the picture reaches
YouTube's player, a tap on Parseh's ⛶ over the picture reaches Parseh, and a tap on a line plays from that line.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shlex
import subprocess
import time
from urllib.request import urlopen

from websockets.sync.client import connect

from acceptance import APP, Page, Target, until

VIDEO = "M7lc1UVf-VE"
APP_HOST = "https://" + APP
SEGMENTS = [{"start": 0, "text": "The first line.", "chunks": [{"fa": "The first", "en": "the first"}, {"fa": "line.", "en": "line"}]},
            {"start": 8, "text": "The second line.", "chunks": [{"fa": "The second", "en": "the second"}, {"fa": "line.", "en": "line"}]},
            {"start": 15, "text": "The third line.", "chunks": [{"fa": "The third", "en": "the third"}, {"fa": "line.", "en": "line"}]}]


def file_video(target, video, segments, tries=60):
    """A library record in the app's own tree, written as the app (debug builds only)."""
    folder = f"no_backup/parseh/youtube/videos/english/{video}"
    record = {"id": video, "url": f"https://www.youtube.com/watch?v={video}", "title": "YouTube playback probe",
              "language": "en", "gloss": "en", "channel": "Probe"}
    notes = {"video": video, "language": "en", "segments": segments}
    until("the app's installed tree", lambda: "youtube" in target.adb(
        "shell", "run-as", APP, "ls", "no_backup/parseh", check=False), tries)
    for name, body in (("video.json", record), ("annotations.json", notes)):
        script = f"mkdir -p {folder} && cat > {folder}/{name}"
        subprocess.run(["adb", "-s", target.serial, "shell", "run-as", APP, "sh", "-c", shlex.quote(script)],
                       input=json.dumps(body), text=True, check=True, timeout=60)


def targets(target, stack):
    pid = until("Parseh's activity process", target.pid)
    port = target.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
    stack.callback(target.adb, "forward", "--remove", "tcp:" + port, check=False)
    return lambda: json.load(urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5))


def others(listing):
    """The page targets that are not Parseh's loopback page (DevTools lists a page loaded with
    loadDataWithBaseURL as about:blank; its location is the base URL)."""
    return [t for t in listing() if t.get("type") == "page" and not t.get("url", "").startswith("http://127.0.0.1:")]


def player_page(stack, listing):
    def found():
        for tab in others(listing):
            sock = connect(tab["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None, close_timeout=3,
                           max_size=16 << 20)
            page = Page(sock)
            if plain(page, "location.href") == APP_HOST + "/":
                stack.callback(sock.close)
                return page
            sock.close()
        return None
    return until("the player WebView", found, 60)


def plain(page, expression):
    """Evaluated with no user gesture: what the page could do on its own."""
    result = page.cdp("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
    return result["result"].get("value")


def logcat(target):
    return target.adb("logcat", "-d", "-s", "ParsehPlayer:I")


def screen_tap(target, page, selector_js):
    """A real Android touch at the centre of the element (CSS px times the device pixel ratio)."""
    x, y = page.js("(() => { const r = (" + selector_js + ").getBoundingClientRect(), d = devicePixelRatio;"
                   " return [Math.round((r.left + r.width / 2) * d), Math.round((r.top + r.height / 2) * d)]; })()")
    target.adb("shell", "input", "tap", str(x), str(y))
    return x, y


def state(page):
    return page.js("(() => { const p = window.ParsehPlayer; return p ? {kind: p.kind(), ready: p.ready(),"
                   " playing: !p.paused(), time: p.time()} : {}; })()")


def advancing(page, seconds=1.0, timeout=40):
    first = until("the video playing", lambda: (lambda s: s.get("playing") and s)(state(page)), timeout)["time"]
    return until("time advancing", lambda: (lambda s: s.get("time", 0) - first >= seconds and s)(state(page)), 20)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True, help="debug APK built against this Parseh")
    parser.add_argument("--shots", type=Path, help="folder for screenshots")
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    target.adb("install", "-t", str(args.app))
    with ExitStack() as stack:
        stack.callback(target.adb, "uninstall", APP, check=False)
        target.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
        target.adb("shell", "settings", "put", "system", "user_rotation", "0")
        target.open()
        page = target.page(stack)
        file_video(target, VIDEO, SEGMENTS)
        target.adb("logcat", "-c")
        page.goto(f"/youtube/v/{VIDEO}/")
        listing = targets(target, stack)
        until("the door's player", lambda: state(page).get("kind") == "youtube")

        # The door: the shell's player, no frame or script of YouTube's in Parseh's page, the box see-through.
        door = page.js("({yta: document.documentElement.classList.contains('yta'), offered: !!ParsehApp.player,"
                       " frames: [...document.querySelectorAll('iframe')].filter(f => /youtube/.test(f.src)).length,"
                       " api: !!document.querySelector('script[src*=\"youtube.com\"]'),"
                       " yt: document.querySelector('#yt').tagName,"
                       " paint: ['html', 'body', '#playerwrap', '#vid', '#yt'].map(s =>"
                       "   getComputedStyle(document.querySelector(s)).backgroundColor)})")
        assert door["yta"] and door["offered"] and door["frames"] == 0 and not door["api"], door
        assert door["yt"] == "DIV" and all(c == "rgba(0, 0, 0, 0)" for c in door["paint"]), door
        until("the player ready", lambda: state(page).get("ready"), 60)

        player = player_page(stack, listing)
        # The player WebView: its own channel, nothing of AndroidBridge's, its address the app's ID.
        own = plain(player, "({href: location.href, host: typeof ParsehPlayerHost, app: typeof ParsehApp,"
                            " bridge: typeof ParsehHost, frames: document.querySelectorAll('iframe').length})")
        assert own == {"href": APP_HOST + "/", "host": "object", "app": "undefined", "bridge": "undefined",
                       "frames": 1}, own
        # YouTube's frame is never given the channel.
        contexts = []
        player.counter += 1
        player.socket.send(json.dumps({"id": player.counter, "method": "Runtime.enable", "params": {}}))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                msg = json.loads(player.socket.recv(timeout=1))
            except TimeoutError:
                break
            if msg.get("method") == "Runtime.executionContextCreated":
                contexts.append(msg["params"]["context"])
        frames = [c for c in contexts if c.get("origin", "").startswith("https://www.youtube.com")]
        assert frames, contexts
        asked = 0
        for c in frames:
            try:
                seen = player.cdp("Runtime.evaluate", expression="typeof ParsehPlayerHost + '/' + typeof ParsehApp",
                                  contextId=c["id"], returnByValue=True)["result"]["value"]
            except RuntimeError as gone:
                # a frame of YouTube's that has gone since (it makes and drops a few)
                assert "Cannot find context" in str(gone), gone
                continue
            asked += 1
            assert seen == "undefined/undefined", (c, seen)
        assert asked, frames
        # Every request for the app's host is answered inside the app.
        answered = plain(player, "Promise.all(['https://" + APP + "/favicon.ico', 'https://" + APP + "/x?y=1',"
                                 " 'http://" + APP + "/plain'].map(u => fetch(u).then(r => r.status, e => 'error')))")
        assert answered[:2] == [404, 404], answered
        log = logcat(target)
        for path in ("/favicon.ico", "/x?y=1"):
            assert f"answered in the app: GET {APP_HOST}{path}" in log, log
        # The loopback server is not reachable from it.
        origin = page.js("location.origin")
        assert plain(player, f"fetch({json.dumps(origin + '/')}).then(r => r.status, e => 'error')") in (403, "error")

        # Nothing plays before a touch: a play the page asks for on its own is refused by the shell.
        assert plain(page, "ParsehApp.player.send({cmd: 'play', seq: 1})") is False
        time.sleep(3)
        assert not state(page)["playing"], state(page)
        assert "play refused: no touch" in logcat(target)

        # A tap on the picture reaches YouTube's own player.
        if args.shots:
            target.adb("shell", "screencap", "-p", "/sdcard/a2.png")
            target.adb("pull", "/sdcard/a2.png", str(args.shots / "a2-door-before-tap.png"))
        screen_tap(target, page, "document.querySelector('#yt')")
        played = advancing(page)
        print("Tap on the picture: playing, time", played["time"], flush=True)
        referers = re.findall(r"embed /embed/" + re.escape(VIDEO) + r" referer (\S+)", logcat(target))
        assert referers and set(referers) == {APP_HOST + "/"}, referers
        print("Referer of the embed request:", referers[0], flush=True)
        if args.shots:
            target.adb("shell", "screencap", "-p", "/sdcard/a2.png")
            target.adb("pull", "/sdcard/a2.png", str(args.shots / "a2-door-playing-upright.png"))

        # A tap on a line starts the video from that line.
        screen_tap(target, page, "document.querySelectorAll('.seg')[2]")
        until("the third line playing", lambda: (lambda s: s.get("playing") and 15 <= s["time"] < 25)(state(page)), 20)
        print("Tap on a line: playing from", state(page)["time"], flush=True)

        # The player cannot leave its page: a navigation is cancelled and handed outside.
        plain(player, "location.href = 'https://www.youtube.com/watch?v=" + VIDEO + "'; true")
        until("navigation cancelled", lambda: "navigation cancelled, opened outside: https://www.youtube.com/watch"
              in logcat(target), 15)
        def back_in_parseh():
            rows = [row for row in target.adb("shell", "dumpsys", "activity", "activities").splitlines()
                    if "topResumedActivity" in row]
            if any(APP + "/.MainActivity" in row for row in rows):
                return True
            # whatever opened the link (YouTube's app on this emulator) is stopped: a disposable target
            for row in rows:
                other = re.search(r" ([\w.]+)/", row)
                if other and other[1] != APP:
                    print("The link opened in", other[1], flush=True)
                    target.adb("shell", "am", "force-stop", other[1])
            time.sleep(2)
            return False
        until("back in Parseh", back_in_parseh, 60)
        assert plain(player, "location.href") == APP_HOST + "/", "the player page stayed"

        # Sideways, the whole screen: ⛶ over the picture is Parseh's.
        target.adb("shell", "settings", "put", "system", "user_rotation", "1")
        until("sideways", lambda: page.js("innerWidth > innerHeight"))
        until("⛶ shown", lambda: page.js("!!document.querySelector('.m-vfull')?.getClientRects().length"))
        def whole():
            if page.js("document.documentElement.classList.contains('m-vfullon')"):
                return True
            # the first touch may only bring the faded controls back
            screen_tap(target, page, "document.querySelector('.m-vfull')")
            time.sleep(1.5)
            return False
        until("the whole-screen layout", whole, 20)
        if not state(page)["playing"]:
            screen_tap(target, page, "document.querySelectorAll('.seg')[0]")
        until("the line said over the picture", lambda: page.js(
            "!!document.querySelector('.m-subs')?.textContent.trim()"), 30)
        # what the page draws behind the box is cut out of it; the transcript is not drawn over the picture
        hidden = page.js("(() => { const r = document.querySelector('#yt').getBoundingClientRect();"
                         " const e = document.elementFromPoint(r.left + r.width * .75, r.top + r.height * .5);"
                         " return !document.querySelector('main').contains(e); })()")
        assert hidden, "the transcript shows through the box"
        time.sleep(1.5)
        if args.shots:
            target.adb("shell", "screencap", "-p", "/sdcard/a2.png")
            target.adb("pull", "/sdcard/a2.png", str(args.shots / "a2-door-whole-screen.png"))
        # "lines around" lies over the picture there: a tap on it is Parseh's
        over = page.js("(() => { const b = document.querySelector('#yt').getBoundingClientRect(),"
                       " f = document.querySelector('.m-vctx').getBoundingClientRect(), x = f.left + f.width / 2,"
                       " y = f.top + f.height / 2; return x > b.left && x < b.right && y > b.top && y < b.bottom; })()")
        assert over, "'lines around' is not over the picture on the whole screen"
        was = page.js("document.querySelector('.m-vctx').getAttribute('aria-pressed')")

        def pressed():
            if page.js("document.querySelector('.m-vctx').getAttribute('aria-pressed')") != was:
                return True
            screen_tap(target, page, "document.querySelector('.m-vctx')")
            time.sleep(1.5)
            return False
        until("'lines around' over the picture taken by Parseh", pressed, 20)
        print("Tap on 'lines around' over the picture: Parseh's", flush=True)
        target.adb("shell", "settings", "put", "system", "user_rotation", "0")
        # Leaving the page takes the player WebView away.
        page.goto("/m/videos/")
        until("the player WebView gone", lambda: not others(listing), 20)
        print("PASS: the app's own player", flush=True)


if __name__ == "__main__":
    run()
