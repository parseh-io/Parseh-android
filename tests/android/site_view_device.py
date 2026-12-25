#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The site view (SiteActivity) on a disposable emulator, against a stand-in for the site served from this host.

THE REAL SITE IS NEVER ASKED. The stand-in exists only in a debug build (app/src/debug SiteFixture): the suite refuses
any APK that is not debuggable. It writes the stand-in's file into the app before the first press, and the app loads
nothing unless the stand-in answers its canary token. The suite checks that too: a wrong token first, which must
load nothing, and then, for every press, the stand-in's log must show the canary before any page of a word. Any
request this host's stand-in does not know is answered 404 and fails the run.

What it checks, through the Parseh page's ParsehApp.onlineDictionary.lookUp and the view's own DevTools:
 1. a wrong canary token: the press answers "unreadable" and no word page is asked;
 2. one press, one page, one capture: an entry comes back in the agreed shape, the view closes, and the site's page
    could see neither ParsehApp nor ParsehHost nor ParsehPlayerHost;
 3. "No results found." comes back as absent;
 4. a word page that draws its list late: a tapped link, a tapped other word, a pop-up and a download asked by
    taps all load nothing, then the list draws and the capture is taken;
 5. a check that passes by itself (a non-tap redirect on the stand-in) and a check passed by hand (a tapped button);
 6. nothing of the site kept: a cookie the stand-in set is not sent with the next press;
 7. the page cannot reach the device's own addresses: an image and a frame on another loopback port never arrive;
 8. Back answers closed (✕ calls the same close; it is the owner's cell to press it);
 9. a check that never passes: after 90 seconds the site's page is gone, a plain line stays, and Back answers
    unreadable; the stand-in is asked nothing after the give-up.

    tests/android/site_view_device.py --serial emulator-5560 --app app/build/outputs/apk/debug/app-debug.apk
"""
import argparse
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import threading
import time
from urllib.parse import quote, unquote, urlparse
from urllib.request import urlopen

from acceptance import APP, Page, Target, until
from translator_device import later

PAGES = Path(__file__).resolve().parents[1] / "fixtures/site"
CANARY = "/__parseh_site_fixture"
FILE = "site-fixture.json"
# Invented words. The stand-in answers these alone.
ENTRY, ABSENT, LATE, AUTO, HAND, OTHER, NEVER = "نمونک", "ناواژک", "دیرک", "خودک", "دستک", "دیگرک", "هرگزک"


class Stand:
    """The stand-in for the site: tests/fixtures/site/ and a few pages of its own, a log of every request."""

    def __init__(self, port, leak_port):
        self.port, self.leak_port = port, leak_port
        self.token = secrets.token_hex(16)
        self.log, self.unknown, self.lock = [], [], threading.Lock()

    def page(self, name):
        return (PAGES / name).read_text(encoding="utf-8")

    def answer(self, handler):
        url = urlparse(handler.path)
        path = unquote(url.path)
        with self.lock:
            self.log.append({"path": path, "query": url.query, "cookie": handler.headers.get("Cookie", "")})
        if path == CANARY:
            return 200, "text/plain", self.token, {}
        if path == "/report":
            return 204, "text/plain", "", {}
        if path == "/__check/verify":
            return 302, "text/plain", "", {"Location": "/en/dictionary/" + quote(HAND),
                                           "Set-Cookie": "passed=1; Path=/"}
        word = path[len("/en/dictionary/"):] if path.startswith("/en/dictionary/") else None
        seen = {"Set-Cookie": "seen=1; Path=/; Max-Age=86400"}
        probe = ('<script>new Image().src = "/report?app=" + typeof window.ParsehApp + "&host=" + typeof window.ParsehHost'
                 ' + "&player=" + typeof window.ParsehPlayerHost;</script>'
                 f'<img src="http://127.0.0.1:{self.leak_port}/leak.png"><iframe src="http://127.0.0.1:{self.leak_port}/leak"></iframe>')
        if word == ENTRY:
            return 200, "text/html", self.page("entry.html").replace("</body>", probe + "</body>"), seen
        if word == ABSENT:
            return 200, "text/html", self.page("absent.html"), seen
        if word == LATE:
            entry = self.page("entry.html")
            start, end = entry.index('<div id="w0" class="list-view">'), entry.index("</section>")
            listed = entry[start:end]
            late = entry[:start] + '<div id="w0" class="list-view"></div></div>' + entry[end:]
            tools = ('<p><a id="link" href="/en/about">About</a> <a id="other" href="/en/dictionary/' + quote(OTHER)
                     + '">other</a> <button id="pop" onclick="window.open(\'/en/popup\')">pop</button>'
                     ' <a id="file" href="/file.bin" download>file</a></p>'
                     '<script>setTimeout(() => { document.querySelector(".words-container").innerHTML = '
                     + json.dumps(listed) + '; }, 15000);</script>')
            return 200, "text/html", late.replace("<section>", "<section>" + tools, 1), seen
        if word == AUTO:
            if "passed=1" in handler.headers.get("Cookie", ""):
                return 200, "text/html", self.page("entry.html"), {}
            check = self.page("check.html").replace("</body>", '<script>setTimeout(() => { document.cookie = '
                                                    '"passed=1; path=/"; location.replace(location.href); }, 1500);'
                                                    '</script></body>')
            return 200, "text/html", check, {}
        if word == NEVER:
            return 200, "text/html", self.page("check.html"), {}
        if word == HAND:
            if "passed=1" in handler.headers.get("Cookie", ""):
                return 200, "text/html", self.page("entry.html"), {}
            check = self.page("check.html").replace("</body>", '<form method="get" action="/__check/verify">'
                                                    '<button id="verify" style="font-size:40px">I am a person</button>'
                                                    '</form></body>')
            return 200, "text/html", check, {}
        if path in ("/site.css", "/favicon.ico"):
            return 200, "text/css", "", {}
        with self.lock:
            self.unknown.append(path)
        return 404, "text/plain", "", {}

    def serve(self, stack, port):
        stand = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                code, mime, body, headers = stand.answer(self)
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", mime + "; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)
            do_POST = do_GET

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        return server

    def since(self, mark):
        with self.lock:
            return self.log[mark:]

    def mark(self):
        with self.lock:
            return len(self.log)


class Leak:
    """A second loopback port on the device: nothing of the site's page may ever reach it."""

    def __init__(self):
        self.hits = []

    def serve(self, stack, port):
        leak = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                leak.hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)


def write_file(target, origin, token):
    body = json.dumps({"origin": origin, "canary": token})
    subprocess.run(["adb", "-s", target.serial, "shell", "run-as", APP, "sh", "-c", f"cat > files/{FILE}"],
                   input=body, text=True, check=True, timeout=30)
    back = target.adb("shell", "run-as", APP, "cat", f"files/{FILE}")
    assert json.loads(back) == json.loads(body), back


def site_page(target, stack):
    """The site view's WebView, through its own DevTools socket (the :site process of a debug build)."""
    pid = until("the site view's process", lambda: target.adb("shell", "pidof", APP + ":site", check=False), 30)
    port = target.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
    stack.callback(target.adb, "forward", "--remove", "tcp:" + port, check=False)

    def attached():
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                return next((t for t in json.load(response) if t.get("type") == "page"), None)
        except Exception:
            return None
    tab = until("the site view's page", attached, 30)
    from websockets.sync.client import connect
    sock = stack.enter_context(connect(tab["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None,
                                       close_timeout=3, max_size=16 << 20))
    return Page(sock)


def tap(view, selector):
    """A tap the WebView takes for the person's (DevTools input): a gesture."""
    x, y = view.cdp("Runtime.evaluate", expression="(() => { const r = document.querySelector(" + json.dumps(selector)
                    + ").getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()",
                    returnByValue=True)["result"]["value"]
    for kind in ("mousePressed", "mouseReleased"):
        view.cdp("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
    time.sleep(1.5)


def press(page, word):
    """The page's press: a Promise, started now; its outcome is read by `answer`."""
    page.counter_press = getattr(page, "counter_press", 0) + 1
    slot = f"__site{page.counter_press}"
    page.js(f"window.{slot} = null; ParsehApp.onlineDictionary.lookUp('dehkhoda', {json.dumps(word)})"
            f".then(v => window.{slot} = [true, v], e => window.{slot} = [false, String(e && e.message)]); true")
    return slot


def answer(page, slot, timeout=90):
    ok, value = until("the view's answer", lambda: page.js(f"window.{slot}"), timeout)
    assert ok, value
    return value


def view_gone(target):
    until("the site view closed", lambda: not any(
        "SiteActivity" in row and ("topResumedActivity" in row or "mResumedActivity" in row)
        for row in target.adb("shell", "dumpsys", "activity", "activities").splitlines()), 20)


def words_asked(rows):
    return [r["path"] for r in rows if r["path"].startswith("/en/dictionary/")]


def check(target, page, stack, app, port=18765, leak_port=18766):
    """The nine cells, on a Parseh already installed from APP and open on PAGE (acceptance.py --only site-view, or
    run() below). The stand-in and its two reverse port forwards are this suite's own, opened and removed on STACK."""
    assert int(target.adb("shell", "getprop", "ro.build.version.sdk")) >= 28, "the view needs Android 9 or later"
    assert "DEBUGGABLE" in target.adb("shell", "dumpsys", "package", APP), (
        "not a debug build: it would show the real site; stopped")
    origin = f"http://127.0.0.1:{port}"
    stand, leak = Stand(port, leak_port), Leak()
    stand.serve(stack, port)
    leak.serve(stack, leak_port)
    with urlopen(origin + CANARY, timeout=5) as r:
        assert r.read().decode() == stand.token, "the stand-in does not answer on this host"
    for forward in (port, leak_port):
        target.adb("reverse", "--no-rebind", f"tcp:{forward}", f"tcp:{forward}")
        stack.callback(target.adb, "reverse", "--remove", f"tcp:{forward}", check=False)
    assert page.js("ParsehApp.onlineDictionary.sources()") == ["dehkhoda"]

    def checked_press(word, during=None):
        mark = stand.mark()
        slot = press(page, word)
        if during:
            during()
        got = answer(page, slot)
        rows = stand.since(mark)
        assert rows and rows[0]["path"] == CANARY, ("the canary first", rows[:3])
        return got, rows

    # 1. A wrong token: nothing loads.
    write_file(target, origin, "0" * 32)
    mark = stand.mark()
    got = answer(page, press(page, ENTRY))
    assert got["state"] == "unreadable", got
    assert [r["path"] for r in stand.since(mark)] == [CANARY], stand.since(mark)
    print("PASS: 1. wrong canary: unreadable, nothing loaded", flush=True)
    write_file(target, origin, stand.token)

    # 2. One press, one page, one capture.
    got, rows = checked_press(ENTRY)
    assert got["state"] == "entry" and got["word"] == ENTRY and got["source"] == "dehkhoda", got
    assert got["url"] == origin + "/en/dictionary/" + quote(ENTRY, safe=""), got["url"]
    blocks = got["content"]["blocks"]
    assert [b["key"] for b in blocks] == ["1001", "1002"], blocks
    assert set(blocks[0]) == {"key", "dictionary", "headword", "pron", "source", "pos", "body"}, blocks[0]
    assert "||" in blocks[0]["body"], blocks[0]
    assert words_asked(rows) == ["/en/dictionary/" + ENTRY], words_asked(rows)
    view_gone(target)
    report = until("the page's report", lambda: next((r for r in stand.log if r["path"] == "/report"), None), 10)
    assert report["query"] == "app=undefined&host=undefined&player=undefined", report
    print("PASS: 2. one press, one page, one capture; the site's page saw nothing of the app", flush=True)

    # 3. No results.
    got, _ = checked_press(ABSENT)
    assert got["state"] == "absent" and got["content"] is None, got
    print("PASS: 3. absent", flush=True)

    # 4. Taps on a word's page do nothing; the capture comes when the list draws.
    def taps():
        view = site_page(target, stack)
        until("the late page", lambda: view.cdp("Runtime.evaluate", expression="!!document.querySelector('#pop')",
                                                returnByValue=True)["result"]["value"], 30)
        for selector in ("#link", "#other", "#pop", "#file"):
            tap(view, selector)
    got, rows = checked_press(LATE, taps)
    assert got["state"] == "entry", got
    asked = [r["path"] for r in rows]
    for never in ("/en/about", "/en/dictionary/" + OTHER, "/en/popup", "/file.bin"):
        assert never not in asked, (never, asked)
    print("PASS: 4. link, other word, pop-up, download: none loaded; captured when the list drew", flush=True)

    # 5. A check that passes by itself, and one passed by hand.
    got, rows = checked_press(AUTO)
    assert got["state"] == "entry" and words_asked(rows).count("/en/dictionary/" + AUTO) == 2, rows
    got, rows = checked_press(HAND, lambda: tap(site_page(target, stack), "#verify"))
    assert got["state"] == "entry" and "/__check/verify" in [r["path"] for r in rows], rows
    print("PASS: 5. the check, by itself and by hand", flush=True)

    # 6. Nothing kept: the stand-in set cookies on every word page; the next press sends none.
    _, rows = checked_press(ABSENT)
    assert all(not r["cookie"] for r in rows), rows
    _, rows = checked_press(AUTO)
    assert not rows[1]["cookie"], "the check's pass is not kept either: " + str(rows[:3])
    print("PASS: 6. no cookie kept between presses", flush=True)

    # 7. The device's own addresses.
    assert leak.hits == [], leak.hits
    print("PASS: 7. nothing reached another loopback port", flush=True)

    # 8. Back.
    slot = press(page, LATE)
    site_page(target, stack)
    target.adb("shell", "input", "keyevent", "KEYCODE_BACK")
    assert answer(page, slot)["state"] == "closed"
    print("PASS: 8. Back: closed", flush=True)
    # 9. A check that never passes: the view gives up after 90 seconds.
    slot = press(page, NEVER)
    view = site_page(target, stack)
    started = time.monotonic()
    until("the give-up", lambda: "did not appear" in target.adb("shell", "uiautomator", "dump", "/dev/tty",
                                                                 check=False), 120)
    assert time.monotonic() - started >= 85, "gave up early"
    mark = stand.mark()
    time.sleep(5)
    assert stand.since(mark) == [], stand.since(mark)
    target.adb("shell", "input", "keyevent", "KEYCODE_BACK")
    assert answer(page, slot)["state"] == "unreadable"
    print("PASS: 9. gave up after 90 s with a plain line; Back: unreadable", flush=True)
    assert stand.unknown == [], stand.unknown
    print("PASS: the site view on the stand-in", flush=True)

def run():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True, help="a DEBUG APK: only it has the stand-in")
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--leak-port", type=int, default=18766)
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    with ExitStack() as stack:
        target.adb("install", "-t", str(args.app))
        stack.callback(target.adb, "uninstall", APP, check=False)
        target.open()
        check(target, target.page(stack), stack, args.app, args.port, args.leak_port)

if __name__ == "__main__":
    run()
