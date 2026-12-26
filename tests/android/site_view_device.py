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
 6. the site's cookies are kept from one press to the next, the check's pass too, and gone once the app starts again;
 7. the page cannot reach the device's own addresses: an image and a frame on another loopback port never arrive;
 8. Back answers closed (✕ calls the same close; it is the owner's cell to press it);
 9. a check that never passes: after 90 seconds the site's page is gone, a plain line stays, and Back answers
    unreadable; the stand-in is asked nothing after the give-up;
10. a check whose button is in a frame from a second stand-in origin (the widget's host): the frame loads, takes the
    tap, asks its own host, tells the top page by postMessage, and the list comes and is captured;
11. the same check whose frame instead navigates itself on the tap: it moves, and the list is captured;
12. the check of 10, after which the page changes in place (its address unchanged): the list is captured.
--cells 10,11,12 runs only those (and the stand-in's set-up).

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
# A check whose button sits in a frame from a host of its own (the widget), as the real site showed on 2026-12-26.
FRAMED, FRAMED_NAV, FRAMED_INPLACE = "قابک", "قاب‌روک", "قاب‌جاک"


class Stand:
    """The stand-in for the site: tests/fixtures/site/ and a few pages of its own, a log of every request."""

    def __init__(self, port, leak_port, widget_port=None):
        self.port, self.leak_port, self.widget_port = port, leak_port, widget_port
        self.widget_passed = False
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
                                           "Set-Cookie": "hand_passed=1; Path=/"}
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
                     + json.dumps(listed).replace("</", "<\\/") + '; }, 15000);</script>')
            return 200, "text/html", late.replace("<section>", "<section>" + tools, 1), seen
        if word == AUTO:
            if "auto_passed=1" in handler.headers.get("Cookie", ""):
                return 200, "text/html", self.page("entry.html"), {}
            check = self.page("check.html").replace("</body>", '<script>setTimeout(() => { document.cookie = '
                                                    '"auto_passed=1; path=/"; location.replace(location.href); }, 1500);'
                                                    '</script></body>')
            return 200, "text/html", check, {}
        if word in (FRAMED, FRAMED_NAV, FRAMED_INPLACE):
            # The check at the word's own address; after the pass the same address answers with the list, by a reload
            # the page does itself, or (FRAMED_INPLACE) by the page changing in place, its address unchanged.
            if self.widget_passed:
                self.widget_passed = False
                return 200, "text/html", self.page("entry.html"), {}
            widget = f"http://127.0.0.1:{self.widget_port}"
            frame = "/frame-nav" if word == FRAMED_NAV else "/frame"
            then = ("fetch(location.href).then(r => r.text()).then(t => { document.open(); document.write(t); "
                    "document.close(); })" if word == FRAMED_INPLACE else "location.replace(location.href)")
            check = self.page("check.html").replace("</body>", (
                f'<iframe id="widget" src="{widget}{frame}" style="width:320px;height:160px;border:0"></iframe>'
                '<script>addEventListener("message", e => { if (e.origin === ' + json.dumps(widget)
                + ' && e.data === "passed") ' + then + '; });</script></body>'))
            return 200, "text/html", check, {}
        if word == NEVER:
            return 200, "text/html", self.page("check.html"), {}
        if word == HAND:
            if "hand_passed=1" in handler.headers.get("Cookie", ""):
                return 200, "text/html", self.page("entry.html"), {}
            check = self.page("check.html").replace("</body>", '<form method="get" action="/__check/verify">'
                                                    '<button id="verify" style="font-size:40px">I am a person</button>'
                                                    '</form></body>')
            return 200, "text/html", check, {}
        if path in ("/site.css", "/favicon.ico"):
            return 200, "text/css", "", {}
        if path == "/file.bin":   # the WebView asks for a download before the view drops it
            return 200, "application/octet-stream", "x", {"Content-Disposition": 'attachment; filename="file.bin"'}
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


class Widget:
    """The check's widget, from a host of its own (a third loopback port): a frame with one button."""

    def __init__(self, stand):
        self.stand, self.hits = stand, []

    def serve(self, stack, port):
        widget = self
        button = '<button id="press" style="position:fixed;inset:0;width:100%;height:100%;font-size:32px">I am a person</button>'

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = urlparse(self.path).path
                widget.hits.append(path)
                body, headers = "", {}
                if path == "/frame":
                    body = ('<!DOCTYPE html><body style="margin:0">' + button + '<script>document.getElementById("press")'
                            '.onclick = () => fetch("/verify").then(r => r.text()).then(t => { if (t === "ok") '
                            'parent.postMessage("passed", "*"); });</script></body>')
                elif path == "/frame-nav":
                    body = ('<!DOCTYPE html><body style="margin:0"><a id="press" href="/done" style="display:block;'
                            'position:fixed;inset:0;font-size:32px">I am a person</a></body>')
                elif path == "/done":
                    widget.stand.widget_passed = True
                    body = '<!DOCTYPE html><body><script>parent.postMessage("passed", "*");</script></body>'
                elif path == "/verify":
                    widget.stand.widget_passed = True
                    body = "ok"
                data = body.encode("utf-8")
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", ("text/plain" if path in ("/verify", "/echo") else "text/html")
                                 + "; charset=utf-8")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)


def write_file(target, origin, token, widget=None):
    # adb shell joins its arguments into one line for the device's shell: the quotes keep the redirect inside run-as.
    body = json.dumps({"origin": origin, "canary": token, **({"widget": widget} if widget else {})})
    subprocess.run(["adb", "-s", target.serial, "shell", "run-as", APP, "sh", "-c", f"'mkdir -p files && cat > files/{FILE}'"],
                   input=body, text=True, check=True, timeout=30)
    back = target.adb("shell", "run-as", APP, "cat", f"files/{FILE}")
    assert json.loads(back) == json.loads(body), back


def site_page(target, stack, word):
    """The site view's WebView on WORD's page, through its own DevTools socket (the :site process of a debug build).
    The process outlives one view, so an earlier view's page may still be listed while it closes."""
    pid = until("the site view's process", lambda: target.adb("shell", "pidof", APP + ":site", check=False), 30)
    port = target.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
    stack.callback(target.adb, "forward", "--remove", "tcp:" + port, check=False)

    def attached():
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                # the stand-in's page, not the view's first blank one: that navigates away under the socket
                return next((t for t in json.load(response) if t.get("type") == "page"
                             and t.get("url", "").startswith("http://127.0.0.1:")
                             and "/en/dictionary/" + quote(word, safe="") in t.get("url", "")), None)
        except Exception:
            return None
    tab = until("the site view's page", attached, 30)
    from websockets.sync.client import connect
    sock = stack.enter_context(connect(tab["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None,
                                       close_timeout=3, max_size=16 << 20))
    return Page(sock)


def value(view, expression):
    """The expression's value in the view, or None while its page is navigating."""
    try:
        return view.cdp("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")
    except RuntimeError as error:
        if "navigated" in str(error) or "context" in str(error).lower():
            return None
        raise


def tap(view, selector):
    """A tap the WebView takes for the person's (DevTools input): a gesture."""
    until(selector, lambda: value(view, "!!document.querySelector(" + json.dumps(selector) + ")"), 30)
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


def check(target, page, stack, app, port=18765, leak_port=18766, widget_port=18767, cells=None):
    """The twelve cells (CELLS: only those of 10, 11 and 12, if given), on a Parseh already installed from APP and open on
    PAGE (acceptance.py --only site-view, or run() below). The stand-in, its widget's host and the leak port are this
    suite's own, and so are their three reverse port forwards, opened and removed on STACK."""
    assert int(target.adb("shell", "getprop", "ro.build.version.sdk")) >= 28, "the view needs Android 9 or later"
    assert "DEBUGGABLE" in target.adb("shell", "dumpsys", "package", APP), (
        "not a debug build: it would show the real site; stopped")
    origin = f"http://127.0.0.1:{port}"
    stand, leak = Stand(port, leak_port, widget_port), Leak()
    widget = Widget(stand)
    stand.serve(stack, port)
    leak.serve(stack, leak_port)
    widget.serve(stack, widget_port)
    widget_origin = f"http://127.0.0.1:{widget_port}"
    with urlopen(origin + CANARY, timeout=5) as r:
        assert r.read().decode() == stand.token, "the stand-in does not answer on this host"
    for forward in (port, leak_port, widget_port):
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

    if cells is None:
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
            view = site_page(target, stack, LATE)
            until("the late page", lambda: value(view, "!!document.querySelector('#pop')"), 30)
            # The view looks at the page every 0.7 s: before it has seen the (still empty) list, a tap on the site's
            # own host is the check passed by hand, and goes (a known property, docs/webview.md, ruled left as it is).
            # These taps are for a page whose list the view has seen, so the suite waits past that moment.
            time.sleep(3)
            for selector in ("#link", "#other", "#pop", "#file"):
                tap(view, selector)
        mark4 = stand.mark()
        try:
            got, rows = checked_press(LATE, taps)
        except AssertionError as e:
            seen = "?"
            try:
                port = target.adb("forward", "tcp:0", "localabstract:webview_devtools_remote_"
                                  + target.adb("shell", "pidof", APP + ":site", check=False))
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as r:
                    seen = [(t.get("type"), t.get("url")) for t in json.load(r)]
            except Exception as why:
                seen = repr(why)
            raise AssertionError(f"4. {e}; the stand-in was asked {[r['path'] for r in stand.since(mark4)]}; "
                                 f"the view's pages: {seen}") from None
        assert got["state"] == "entry", got
        asked = [r["path"] for r in rows]
        for never in ("/en/about", "/en/dictionary/" + OTHER, "/en/popup"):
            assert never not in asked, (never, asked)
        # The WebView itself asks for a download before it hands it to the view, which drops it: nothing is saved.
        saved = target.adb("shell", "ls", "/sdcard/Download", check=False)
        assert "file.bin" not in saved, saved
        print("PASS: 4. link, other word, pop-up, download: none loaded; captured when the list drew", flush=True)

        # 5. A check that passes by itself, and one passed by hand.
        got, rows = checked_press(AUTO)
        assert got["state"] == "entry" and words_asked(rows).count("/en/dictionary/" + AUTO) == 2, rows
        got, rows = checked_press(HAND, lambda: tap(site_page(target, stack, HAND), "#verify"))
        assert got["state"] == "entry" and "/__check/verify" in [r["path"] for r in rows], rows
        print("PASS: 5. the check, by itself and by hand", flush=True)

        # 6. The store is kept from one view to the next while the app runs, and wiped when the app starts again
        #    (R5): the stand-in's cookie and the check's pass come back at the next press, and not after a restart.
        _, rows = checked_press(ABSENT)
        assert "seen=1" in rows[1]["cookie"], "the site's cookie was not kept: " + str(rows[:3])
        got, rows = checked_press(AUTO)
        assert got["state"] == "entry" and words_asked(rows).count("/en/dictionary/" + AUTO) == 1, (
            "the check's pass was not kept", rows)
        target.adb("shell", "am", "force-stop", APP)
        target.open()
        page = target.page(stack)
        _, rows = checked_press(ABSENT)
        assert not rows[1]["cookie"], "kept after the app started again: " + str(rows[:3])
        got, rows = checked_press(AUTO)
        assert got["state"] == "entry" and words_asked(rows).count("/en/dictionary/" + AUTO) == 2, rows
        print("PASS: 6. the site's cookies kept between presses, and gone after the app started again", flush=True)

        # 7. The device's own addresses.
        assert leak.hits == [], leak.hits
        print("PASS: 7. nothing reached another loopback port", flush=True)

        # 8. Back.
        slot = press(page, LATE)
        site_page(target, stack, LATE)
        target.adb("shell", "input", "keyevent", "KEYCODE_BACK")
        assert answer(page, slot)["state"] == "closed"
        print("PASS: 8. Back: closed", flush=True)
        # 9. A check that never passes: the view gives up after 90 seconds.
        slot = press(page, NEVER)
        view = site_page(target, stack, NEVER)
        started = time.monotonic()
        def screen():
            target.adb("shell", "uiautomator", "dump", "/data/local/tmp/site.xml", check=False)
            return target.adb("shell", "cat", "/data/local/tmp/site.xml", check=False)
        until("the give-up", lambda: "did not appear" in screen(), 120)
        assert time.monotonic() - started >= 85, "gave up early"
        mark = stand.mark()
        time.sleep(5)
        assert stand.since(mark) == [], stand.since(mark)
        target.adb("shell", "input", "keyevent", "KEYCODE_BACK")
        assert answer(page, slot)["state"] == "unreadable"
        print("PASS: 9. gave up after 90 s with a plain line; Back: unreadable", flush=True)

    # The widget's frame: from here on the stand-in's file names it.
    write_file(target, origin, stand.token, widget_origin)

    def tap_frame(word):
        """A tap in the middle of the widget's frame: the button fills the frame, which the top page cannot look into."""
        view = site_page(target, stack, word)
        until("the widget's frame", lambda: "/frame" in widget.hits or "/frame-nav" in widget.hits, 30)
        until("the frame drawn", lambda: value(view, "(() => { const f = document.getElementById('widget'); "
                                                       "return !!f && f.getBoundingClientRect().width > 0; })()"), 30)
        time.sleep(2)
        tap(view, "#widget")

    # 10. The check's button in a frame from the widget's host.
    if cells is None or 10 in cells:
        mark, hits = stand.mark(), len(widget.hits)
        slot = press(page, FRAMED)
        try:
            tap_frame(FRAMED)
        except AssertionError as e:
            raise AssertionError(f"10. the widget's frame: {e}; the widget was asked {widget.hits[hits:]}") from None
        got = answer(page, slot, 60)
        assert got["state"] == "entry", (got, widget.hits[hits:])
        assert widget.hits[hits:] == ["/frame", "/verify"], widget.hits[hits:]
        assert words_asked(stand.since(mark)).count("/en/dictionary/" + FRAMED) == 2, stand.since(mark)
        print("PASS: 10. the check's frame from another host loaded, took the tap, and the list was captured", flush=True)

    # 11. The same, but the frame navigates itself on the tap (R3: a frame moves on a tap as any subresource loads).
    if cells is None or 11 in cells:
        mark, hits = stand.mark(), len(widget.hits)
        slot = press(page, FRAMED_NAV)
        tap_frame(FRAMED_NAV)
        got = answer(page, slot, 60)
        assert got["state"] == "entry", (got, widget.hits[hits:])
        assert widget.hits[hits:] == ["/frame-nav", "/done"], widget.hits[hits:]
        assert words_asked(stand.since(mark)).count("/en/dictionary/" + FRAMED_NAV) == 2, stand.since(mark)
        print("PASS: 11. the check's frame moved itself on the tap, and the list was captured", flush=True)

    # 12. The same check, and after the pass the page changes in place: the address never moves.
    if cells is None or 12 in cells:
        mark, hits = stand.mark(), len(widget.hits)
        slot = press(page, FRAMED_INPLACE)
        tap_frame(FRAMED_INPLACE)
        got = answer(page, slot, 60)
        assert got["state"] == "entry" and [b["key"] for b in got["content"]["blocks"]] == ["1001", "1002"], got
        assert widget.hits[hits:] == ["/frame", "/verify"], widget.hits[hits:]
        assert words_asked(stand.since(mark)).count("/en/dictionary/" + FRAMED_INPLACE) == 2, stand.since(mark)
        print("PASS: 12. the check's frame took the tap, the page changed in place, and the list was captured",
              flush=True)

    assert stand.unknown == [], stand.unknown
    print("PASS: the site view on the stand-in", flush=True)

def run():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True, help="a DEBUG APK: only it has the stand-in")
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--leak-port", type=int, default=18766)
    parser.add_argument("--widget-port", type=int, default=18767)
    parser.add_argument("--cells", type=lambda v: {int(c) for c in v.split(",")}, help="e.g. 10,11")
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    with ExitStack() as stack:
        target.adb("install", "-t", str(args.app))
        stack.callback(target.adb, "uninstall", APP, check=False)
        target.open()
        check(target, target.page(stack), stack, args.app, args.port, args.leak_port, args.widget_port, args.cells)

if __name__ == "__main__":
    run()
