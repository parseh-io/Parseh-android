#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the installed Android shell and a computer unpacked from that APK's payload.

Requires adb, Python 3.12+, websockets and a fresh disposable emulator. The paired
drawing job also needs working TeX and PyMuPDF in the host Python that runs this file.
"""
import argparse
from contextlib import ExitStack
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
import uuid
import zipfile

from websockets.sync.client import connect


APP = "io.parseh.app"
SENDER = "org.example.parsehsender"


def until(description, fn, timeout=40):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(.25)
    raise AssertionError("Timed out waiting for " + description)


def orient(target, landscape):
    size = re.findall(r"(\d+)x(\d+)", target.adb("shell", "wm", "size"))[-1]
    natural_landscape = int(size[0]) > int(size[1])
    rotation = "0" if natural_landscape == landscape else "1"
    target.adb("shell", "settings", "put", "system", "user_rotation", rotation)


class Target:
    def __init__(self, serial):
        self.serial = serial

    def adb(self, *args, check=True):
        return subprocess.run(["adb", "-s", self.serial, *args], check=check,
                              capture_output=True, text=True, timeout=60).stdout.strip()

    def pid(self):
        return self.adb("shell", "pidof", APP, check=False)

    def open(self):
        self.adb("shell", "am", "start", "-W", "-n", APP + "/.MainActivity",
                 "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER")
        until("Parseh activity in the foreground", lambda: any(
            ("topResumedActivity" in row or "mResumedActivity" in row) and APP + "/.MainActivity" in row
            for row in self.adb("shell", "dumpsys", "activity", "activities").splitlines()))

    def page(self, stack):
        pid = until("Parseh's activity process", self.pid)
        # The debugger socket belongs to the debug WebView in the activity's process.
        port = self.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
        stack.callback(self.adb, "forward", "--remove", "tcp:" + port, check=False)

        def attached():
            try:
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                    tabs = json.load(response)
            except (URLError, OSError, ValueError, http.client.HTTPException):
                return None
            return next((tab for tab in tabs if tab.get("url", "").startswith("http://127.0.0.1:")), None)

        tab = until("keyed mobile page in the real WebView", attached, 120)
        sock = stack.enter_context(connect(tab["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None,
                                           close_timeout=3, max_size=16 << 20))
        page = Page(sock)
        def ready():
            try:
                return page.js("!!window.ParsehPage && typeof window.ParsehApp?.deviceId === 'function' "
                               "&& document.readyState === 'complete' && !document.hidden")
            except RuntimeError as error:
                if "context" not in str(error).lower():
                    raise
                return False
        until("mobile document and native bridge", ready, 60)
        return page


class Page:
    def __init__(self, socket):
        self.socket = socket
        self.counter = 0

    def cdp(self, method, **params):
        self.counter += 1
        self.socket.send(json.dumps({"id": self.counter, "method": method, "params": params}))
        while True:
            out = json.loads(self.socket.recv(timeout=40))
            if out.get("id") == self.counter:
                break
        if "error" in out or "exceptionDetails" in out["result"]:
            raise RuntimeError(str(out)[:1200])
        return out["result"]

    def js(self, expression):
        result = self.cdp("Runtime.evaluate", expression=expression, returnByValue=True,
                          awaitPromise=True, userGesture=True)
        return result["result"].get("value")

    def goto(self, path, destination=None):
        destination = destination or path
        old_document = self.js("performance.timeOrigin")
        self.js(f"setTimeout(() => location.assign({json.dumps(path)}), 0); true")
        def arrived():
            actual, stamp, ready = self.js("[location.pathname,performance.timeOrigin,"
                                           "document.readyState === 'complete' && "
                                           "(location.pathname === '/guide/' || !!window.ParsehPage)]")
            # The tablet's settings panes select their initial section with history.replaceState.
            allowed = actual == destination or (destination == "/m/settings/" and actual.startswith(destination))
            return allowed and old_document != stamp and ready
        until(path, arrived)

    def assert_mobile(self):
        from words_device import one_bar
        assert self.js("document.documentElement.dataset.app === 'android' && !!document.title && "
                       "document.title !== 'Not on this device'"), self.js("[location.pathname, document.title]")
        one_bar(self)

    def api(self, path, body=None, method=None, expected=None):
        options = {"method": method or ("POST" if body is not None else "GET")}
        if body is not None:
            options.update(headers={"Content-Type": "application/json"}, body=json.dumps(body))
        status, out = self.js(f"fetch({json.dumps(path)}, {json.dumps(options)}).then(async r => "
                              "[r.status, await r.text()])")
        if expected is None:
            expected = (200, 201, 202)
        assert status in expected, (path, status, out[:350])
        return json.loads(out)


def leave_recents(target):
    """Parseh out of recent apps, as a swipe takes it (build 4 keeps its engine while it is there). By the task's id:
    a swipe in the recent-apps screen takes whichever card is in the middle."""
    rows = target.adb("shell", "dumpsys", "activity", "recents").splitlines()
    ids = [m[1] for row in rows if "* Recent #" in row and ":" + APP + "}" in row
           for m in [re.search(r" #(\d+) type=", row)] if m]
    for task in ids:
        target.adb("shell", "am", "stack", "remove", task, check=False)
    until("Parseh out of recent apps", lambda: not any(
        "* Recent #" in row and ":" + APP + "}" in row
        for row in target.adb("shell", "dumpsys", "activity", "recents").splitlines()), 20)


def start_partner(stack, apk, root, prepare=None, launcher="serve.py", env=None):
    # The partner gets exactly the payload the installed APK carries, including its release manifest.
    # `env` adds variables of the check's own, such as a made-up translator registered by PARSEH_TRANSLATORS.
    with zipfile.ZipFile(apk) as android:
        with android.open("assets/parseh.zip") as source:
            with zipfile.ZipFile(source) as upstream:
                upstream.extractall(root)
    version, = root.glob("parseh-*/VERSION")
    tree = version.parent
    if prepare:
        prepare(tree)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    home = root / "home"
    home.mkdir()
    extra, env = env or {}, {k: v for k, v in os.environ.items() if not k.startswith("PARSEH_")}
    env.update(extra)
    env.update(HOME=str(home), XDG_CACHE_HOME=str(home / ".cache"), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local/share"), PYTHONDONTWRITEBYTECODE="1")
    log = stack.enter_context((root / "partner.log").open("w"))
    process = subprocess.Popen([sys.executable, "-B", str(launcher), "--local", str(port)], cwd=tree,
                               env=env, stdout=log, stderr=subprocess.STDOUT)

    def stop():
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    stack.callback(stop)

    def api(path, body=None, method=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            conn.request(method or ("POST" if body is not None else "GET"), path,
                         body=json.dumps(body) if body is not None else None,
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            data = response.read()
            assert response.status in (200, 201, 202), (path, response.status, data[:300])
            return json.loads(data)
        finally:
            conn.close()

    def running():
        if process.poll() is not None:
            raise RuntimeError("Temporary partner exited: " + (root / "partner.log").read_text()[-1000:])
        try:
            return api("/settings/api/devices/state", {})
        except (ConnectionRefusedError, ConnectionResetError):
            return False

    until("temporary partner", running, 90)
    api.process = process   # a check that makes the computer silent stops this process (SIGSTOP)
    return port, api


def display_size(target, page):
    """The device's display size changed with Parseh open: the page fills the window at the new density, each way."""
    size = [int(n) for n in re.findall(r"(\d+)x(\d+)", target.adb("shell", "wm", "size"))[-1]]
    before = int(re.findall(r"\d+", target.adb("shell", "wm", "density"))[-1])
    width = max(size) if page.js("innerWidth > innerHeight") else min(size)
    origin = page.js("performance.timeOrigin")

    def filled():
        # the window's own pixels over the page's scale, within a pixel of rounding
        return abs(page.js("innerWidth * devicePixelRatio") - width) < 4
    try:
        for density in (round(before * 1.2), round(before * .85)):
            target.adb("shell", "wm", "density", str(density))
            until(f"the density {density}", lambda: abs(page.js("devicePixelRatio") * 160 - density) < 2)
            until(f"the page fills the window at density {density}", filled, 10)
    finally:
        target.adb("shell", "wm", "density", str(before))
    until("the page fills the window again", filled, 10)
    assert page.js("performance.timeOrigin") == origin, "the page was loaded again"
    print("PASS: the page fills the window after the display size changed, without a reload", flush=True)


def document(api, title, base="/studio"):
    md = f"---\ntitle: {title}\nlang: en\ntarget: it\n---\n\n# {title}\n\nOne.\n\nTwo.\n\nThree.\n"
    result = api(base + "/api/docs", {"markdown": md})
    return (result.get("meta") or result)["id"]


def edit_and_restore(target, page, stack):
    doc = document(page.api, "Android acceptance")
    path = "/studio/doc/" + doc + "/edit"
    page.goto(path)
    until("studio editor", lambda: page.js("!!document.querySelector('#src') && !!window.__appEdit"))
    page.js("window.__rotationMarker = 42; const field = document.querySelector('#src'); "
            "field.value += '\\nAndroid draft survives.'; field.dispatchEvent(new Event('input', {bubbles:true}));")
    key = page.js("encodeURIComponent('editor:/studio/doc/' + " + json.dumps(doc) + ")")
    until("draft persisted by Parseh", lambda: "Android draft survives." in json.dumps(page.api("/__drafts/" + key)))
    width = page.js("innerWidth")
    target.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
    old = int(target.adb("shell", "settings", "get", "system", "user_rotation") or "0")
    target.adb("shell", "settings", "put", "system", "user_rotation", str((old + 1) % 4))
    until("WebView resized on rotation", lambda: page.js("innerWidth") != width)
    assert page.js("window.__rotationMarker === 42 && document.querySelector('#src').value.includes('Android draft survives.')")
    page.js("document.querySelector('#ae-more').click()")
    until("studio action sheet", lambda: page.js("!!document.querySelector('.ae-moresheet.dk-in')"))
    target.adb("shell", "input", "keyevent", "BACK")
    until("back consumed by sheet", lambda: not page.js("!!document.querySelector('.ae-moresheet.dk-in')"))
    assert page.js("location.pathname") == path
    def task_id(mode):
        dump = target.adb("shell", "dumpsys", "activity", "activities")
        for line in dump.splitlines():
            if ("* Task{" in line and APP + " " in line and "visible=true " in line and
                    "mode=" + mode + " " in line):
                match = re.search(r"\s#(\d+)\s", line)
                if match:
                    return match.group(1)

    initial_task = until("visible full-screen editor task", lambda: task_id("fullscreen"))
    viewport = page.js("[innerWidth, innerHeight]")
    area = viewport[0] * viewport[1]
    split_viewport = None
    response = None
    target.adb("shell", "am", "start", "-f", "0x14000000", "-n", SENDER + "/.ReaderActivity",
               "--es", "scenario", "split")
    try:
        until("Android placed the editor task in split screen", lambda: task_id("multi-window") == initial_task)
        until("split-screen viewport", lambda: page.js("innerWidth * innerHeight") < area)
        split_viewport = page.js("[innerWidth, innerHeight]")
        assert page.js("window.__rotationMarker === 42 && document.querySelector('#src').value.includes('Android draft survives.')")
        # Keep the actual task hosting the editor when SystemUI dismantles the split pair.
        response = target.adb("shell", "dumpsys", "activity", "service", "SystemUIService",
                              "WMShell", "splitscreen", "exitSplitScreen", initial_task)
        until("SystemUI restored the original editor task to fullscreen",
              lambda: task_id("fullscreen") == initial_task)
        until("expanded editor after leaving split screen", lambda:
              page.js("!document.hidden && innerWidth * innerHeight") > split_viewport[0] * split_viewport[1])
        assert page.js("window.__rotationMarker === 42 && document.querySelector('#src').value.includes('Android draft survives.')")
    except Exception as error:
        error.add_note(f"Parseh task {initial_task}; initial viewport={viewport}, split viewport={split_viewport}, "
                       f"SystemUI exit reply={response!r}")
        try:
            state = page.js("[location.pathname, document.hidden, innerWidth, innerHeight, window.__rotationMarker]")
            tasks = target.adb("shell", "dumpsys", "activity", "activities")
            focus = target.adb("shell", "dumpsys", "window", "windows")
            rows = [line.strip() for line in tasks.splitlines()
                    if "* Task{" in line or "topResumedActivity=" in line]
            rows.extend(line.strip() for line in focus.splitlines()
                        if "mCurrentFocus=" in line or "mFocusedApp=" in line)
            error.add_note("WebView and Android windows at failure: " + repr(state) + "\n" + "\n".join(rows))
        except Exception as diagnostic_error:
            error.add_note("Window diagnostics unavailable: " + str(diagnostic_error))
        raise
    finally:
        target.adb("shell", "am", "force-stop", SENDER)
    target.adb("shell", "settings", "put", "system", "user_rotation", str(old))
    print("PASS: edit survived rotation and split screen without reload and Android back closed the sheet", flush=True)

    target.adb("shell", "input", "keyevent", "HOME")
    # From build 4 the page's process stays while Parseh is in recent apps, so Android's "am kill" spares it.
    # Kill it as a low-memory kill would (a userdebug emulator's su): the draft must still come back.
    until("Parseh in the background", lambda: not any(
        ("topResumedActivity" in row or "mResumedActivity" in row) and APP + "/" in row
        for row in target.adb("shell", "dumpsys", "activity", "activities").splitlines()))
    time.sleep(3)
    def killed():
        pid = target.pid()
        if pid:
            target.adb("shell", "su", "0", "kill", "-9", pid, check=False)
        return not target.pid()
    until("the background activity process killed", killed, 65)
    target.open()
    page = target.page(stack)
    until("reopened editor and persisted draft",
          lambda: page.js("location.pathname") == path and
          page.js("document.querySelector('#src')?.value.includes('Android draft survives.')"))
    print("PASS: process death restored the page and the server-side draft", flush=True)
    return page, doc


def reinstall(target, page, stack, apk, doc):
    identity = page.js("ParsehApp.deviceId()")
    draft_key = page.js("encodeURIComponent('editor:/studio/doc/' + " + json.dumps(doc) + ")")
    previously = page.api("/__drafts/" + draft_key)["draft"]["value"]
    target.adb("install", "-r", "-t", str(apk))
    target.open()
    page = target.page(stack)
    assert page.js("ParsehApp.deviceId()") == identity
    assert page.api("/__drafts/" + draft_key)["draft"]["value"] == previously
    assert page.api("/studio/api/docs/" + doc)
    print("PASS: in-place APK replacement preserved installation identity, document and draft", flush=True)
    return page


def shares(target, page, stack, token):
    def send(scenario, name, toast):
        # A multi-file share can enqueue several long Android toasts. Observe each new
        # exchange with a clear queue, including when consecutive messages share text.
        def notifications():
            return target.adb("shell", "dumpsys", "notification", "--noredact")
        until("previous Review later toasts to finish",
              lambda: not any("ToastRecord" in row and APP in row for row in notifications().splitlines()), 35)
        if scenario != "view":
            target.open()
            until("Parseh foreground for a warm share", lambda: any(
                ("topResumedActivity" in row or "mResumedActivity" in row) and APP + "/" in row
                for row in target.adb("shell", "dumpsys", "activity", "activities").splitlines()))
        target.adb("shell", "am", "start", "-f", "0x14000000", "-n", SENDER + "/.ReaderActivity",
                   "--es", "scenario", scenario, "--es", "text", name)
        until("toast " + toast, lambda: toast in notifications(), 25)
        def still_reader():
            lines = target.adb("shell", "dumpsys", "activity", "activities").splitlines()
            return any(("mResumedActivity" in line or "topResumedActivity" in line)
                       and SENDER + "/" in line for line in lines)
        until("return to Example Reader", still_reader)

    name = "running-" + token
    send("send", name, "Added to Review later: 1 from Example Reader")
    send("send", name, "Already in Review later: 1 from Example Reader")
    send("multiple", "multi-" + token, "Added to Review later: 1 from Example Reader")
    send("refused", "invalid-" + token, "not a Review later file")
    target.open()
    page = target.page(stack)
    page.goto("/later/")
    until("running and multi-share entries on Review later", lambda: page.js(
        f"document.body.innerText.includes({json.dumps(name)}) && "
        f"document.body.innerText.includes({json.dumps('multi-' + token + '-second')})"))

    target.adb("shell", "am", "force-stop", APP)
    name = "stopped-" + token
    send("view", name, "Saved for Review later")
    assert not target.adb("shell", "pidof", APP + ":engine", check=False), "cold share started the engine"
    target.open()
    page = target.page(stack)
    page.goto("/later/")
    until("cold share visible in Review later", lambda: page.js(
        "document.body.innerText.includes(" + json.dumps(name) + ")"))
    print("PASS: sender stayed in front for live, duplicate, multiple, refused and cold file shares", flush=True)
    return page


def pair_partner(target, page, stack, port, computer, host="127.0.0.1"):
    # 10.0.2.2 is this computer over the emulator's own network: nothing is forwarded, and airplane mode cuts it.
    if host == "127.0.0.1":
        target.adb("reverse", "--no-rebind", f"tcp:{port}", f"tcp:{port}")
        stack.callback(target.adb, "reverse", "--remove", f"tcp:{port}", check=False)
    offer = computer("/settings/api/devices/pair-start", {})
    qr = urlsplit(offer["qr"])
    assert qr.scheme == "parseh-pair"
    fields = parse_qs(qr.query)
    paired = page.api("/settings/api/devices/pair-enter",
                      {"address": f"{host}:{port}", "code": fields["code"][0], "fingerprint": fields["fp"][0]})
    peer = paired["partner"]["id"]
    assert paired["partner"]["protocol"] >= 2
    assert any(p["device"]["calls_only"] for p in computer("/settings/api/devices/state", {})["partners"])
    # Since Parseh a0.8.1 a device's first pairing with a computer asks "What comes onto this device?" and,
    # unanswered (mode "ask"), takes nothing of the library. The suites check a device holding everything,
    # so answer Everything, as the pairing sheet's second button does (Parseh docs/sync.md, decision 1).
    if page.api("/m/holds/api/offer")["mode"] == "ask":
        assert page.api("/m/holds/api/mode", {"mode": "all"})["holding"]["mode"] == "all"
    return peer


def pair_and_sync(target, page, stack, apk, root, doc, token, extended=True, deny_notifications=False):
    port, computer = start_partner(stack, apk, root)
    peer = pair_partner(target, page, stack, port, computer)
    other_doc = document(computer, "From partner " + token)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    def arrived():
        return page.js(f"fetch('/studio/api/docs/{other_doc}').then(r => r.status === 200)")
    until("partner document on phone", arrived, 150)
    def sent():
        try:
            return bool(computer("/studio/api/docs/" + doc))
        except AssertionError:
            return False
    until("phone document on partner", sent, 150)
    print("PASS: authenticated calls-only pairing and documents transferred in both directions", flush=True)
    if extended:
        from workflows import remote_work
        remote_work(target, page, stack, peer, computer, root, token, deny_notifications)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--sender", type=Path, required=True)
    parser.add_argument("--orientation", choices=("upright", "sideways"), default="upright")
    parser.add_argument("--deny-notifications", action="store_true",
                        help="refuse the first-job permission and verify the result when reopening")
    parser.add_argument("--fixture-checkout", type=Path, default=Path("../Parseh"),
                        help="upstream checkout containing its app acceptance fixture generator")
    parser.add_argument("--import-kind", choices=["book", "document", "deck", "film", "channel"])
    parser.add_argument("--lock-case", choices=["visible", "first", "directions", "recovery", "idle", "hourly", "boot"], nargs="+",
                        help="run selected screen-lock checks with --only locked-sync")
    parser.add_argument("--timeout-worker", action="store_true",
                        help="deliver a real JobScheduler timeout after ten minutes of hourly work")
    parser.add_argument("--only", choices=["shell", "shares", "pairing", "paired", "locked-sync", "bridge", "exports", "export-recovery", "imports", "platform", "stays-alive", "responsive", "answers", "work-cards",
                                        "words-device", "words-readings", "words-after", "words-list", "words-cards", "sync-device",
                                        "launch-device", "a085-pages", "site-view", "reading-device", "build-end"])
    parser.add_argument("--away-minutes", type=float, default=10,
                        help="how long --only stays-alive spends in another app before it comes back")
    args = parser.parse_args()
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    for package in (APP, SENDER):
        assert "package:" + package not in target.adb("shell", "pm", "list", "packages", package).splitlines(), (
            "Use a fresh disposable emulator. Already installed: " + package)
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parseh-acceptance-")))
        # Keep the installed, reinstalled and paired payload identical even if another local build finishes.
        args.app = Path(shutil.copyfile(args.app, tmp / "tested.apk"))
        for file, package in [(args.app, APP), (args.sender, SENDER)]:
            target.adb("install", "-t", str(file))
            stack.callback(target.adb, "uninstall", package, check=False)
        target.adb("shell", "am", "start", "-n", SENDER + "/.ReaderActivity")
        target.open()
        page = target.page(stack)
        until("Android hub and bridge", lambda: page.js(
            "document.documentElement?.dataset.app === 'android' && !!window.ParsehApp?.deviceId() && !!window.ParsehPage"))
        rotation = target.adb("shell", "settings", "get", "system", "user_rotation")
        automatic = target.adb("shell", "settings", "get", "system", "accelerometer_rotation")
        def restore_orientation():
            for setting, value in (("user_rotation", rotation), ("accelerometer_rotation", automatic)):
                if value in ("null", ""):
                    target.adb("shell", "settings", "delete", "system", setting)
                else:
                    target.adb("shell", "settings", "put", "system", setting, value)
        stack.callback(restore_orientation)
        target.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
        landscape = args.orientation == "sideways"
        orient(target, landscape)
        until("requested " + args.orientation + " orientation", lambda: page.js("innerWidth > innerHeight") == landscape)
        port = page.js("location.port")
        forwarded = target.adb("forward", "tcp:0", "tcp:" + port)
        stack.callback(target.adb, "forward", "--remove", "tcp:" + forwarded, check=False)
        for headers in ({}, {"Cookie": "parseh_app_key=invalid"}):
            conn = http.client.HTTPConnection("127.0.0.1", int(forwarded), timeout=5)
            try:
                conn.request("GET", "/", headers=headers)
                assert conn.getresponse().status == 403, "unkeyed request was served"
            finally:
                conn.close()
        assert page.js("ParsehApp.backgroundSync().then(v => v === 'hourly-wifi')")
        assert page.js("ParsehApp.setBackgroundSync('open-only').then(v => v === 'open-only')")
        token = uuid.uuid4().hex[:8]
        doc = None
        if args.only == "words-device":
            from words_device import run as words
            return words(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "words-readings":
            from words_readings_device import run as words_readings
            return words_readings(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "words-after":
            from words_after_device import run as words_after
            return words_after(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "words-list":
            from words_list_device import run as words_list
            return words_list(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "words-cards":
            from words_cards_device import run as words_cards
            return words_cards(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "a085-pages":
            from pages_a085_device import run as pages_a085
            return pages_a085(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "reading-device":
            from reading_device import run as reading_device
            return reading_device(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "site-view":
            from site_view_device import check as site_view
            return site_view(target, page, stack, args.app)
        if args.only == "sync-device":
            from sync_device import run as sync
            return sync(target, page, stack, args.app, tmp)
        if args.only == "launch-device":
            from launch_device import run as launch
            return launch(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
        if args.only == "responsive":
            from responsive import check as responsive
            responsive(target, page, stack, args.app, tmp)
            return
        if args.only == "answers":
            from answers import run as answers
            answers(target, page, stack)
            return
        if args.only == "work-cards":
            from work_cards import run as work_cards
            work_cards(target, page, stack, args.app, tmp, args.fixture_checkout.resolve())
            return
        if args.only == "stays-alive":
            from stays_alive import run as stays_alive
            stays_alive(target, page, stack, args.away_minutes)
            return
        if args.only == "locked-sync":
            from locked_sync import run as locked_sync
            locked_sync(target, page, stack, args.app, tmp, args.deny_notifications, args.lock_case,
                        args.timeout_worker)
            return
        if args.only in (None, "shell"):
            from words_device import one_bar
            # A development archive can be newer than parseh.lock. Settings must identify what runs.
            with zipfile.ZipFile(args.app) as apk, apk.open("assets/parseh.zip") as stream, zipfile.ZipFile(stream) as payload:
                version_file, = [name for name in payload.namelist() if re.fullmatch(r"parseh-[^/]+/VERSION", name)]
                version = payload.read(version_file).decode().strip()
            shown = page.js("ParsehApp.version()")
            assert re.fullmatch(re.escape(version) + r" \([1-9][0-9]*\)", shown), (version, shown)
            for path in ("/", "/words/", "/m/books/", "/m/videos/", "/studio/", "/studio/prompt", "/exercises/", "/later/",
                         "/m/books/add/", "/m/books/add/recording/", "/m/videos/add/", "/m/docs/add/",
                         "/m/decks/add/", "/licences/", "/m/settings/"):
                page.goto(path)
                page.assert_mobile()
            sections = page.js("[...document.querySelectorAll('.as-row[data-go]')].map(row => row.dataset.go)")
            assert sections, "no sections on the Android Settings page"
            for section in sections:
                page.goto("/m/settings/" + section + "/")
                page.assert_mobile()
                assert page.js("document.querySelector('.as-sec.as-open')?.id") == "as-" + section
            for source, destination in (("/books/", "/m/books/"), ("/youtube/", "/m/videos/"),
                                        ("/m/install/", "/"), ("/m/kept/", "/")):
                page.goto(source, destination)
                page.assert_mobile()
            page.goto("/guide/")
            assert page.js("document.title === 'Parseh guide'")
            for path in ("/settings/network/", "/studio/new", "/anki/sync/"):
                page.goto(path)
                assert page.js("document.title === 'Not on this device'"), path
                one_bar(page)
            print("PASS: keyed server, app-mode pages, bridge and browser-page refusal", flush=True)
            page, doc = edit_and_restore(target, page, stack)
            display_size(target, page)
            page = reinstall(target, page, stack, args.app, doc)
        failures = []
        if args.only in (None, "shares"):
            page = shares(target, page, stack, token)
        if args.only in (None, "bridge"):
            from bridge_acceptance import run as bridge_checks
            try:
                page = bridge_checks(target, page, stack, tmp) or page
            except Exception as error:
                print("FAIL: native bridge:", error, flush=True)
                failures.append(error)
                target.open()
                page = target.page(stack)
        if args.only in ("exports", "export-recovery"):
            from bridge_acceptance import exports
            page = exports(target, page, stack, tmp, reclaim=args.only == "export-recovery")
        if args.only in (None, "imports"):
            from imports import run as import_checks
            try:
                import_checks(target, page, stack, tmp, args.fixture_checkout.resolve(), args.import_kind)
            except Exception as error:
                failures.append(error)
        if args.only in (None, "pairing", "paired"):
            doc = doc or document(page.api, "Android acceptance")
            try:
                pair_and_sync(target, page, stack, args.app, tmp, doc, token, extended=args.only != "pairing",
                              deny_notifications=args.deny_notifications)
            except Exception as error:
                print("FAIL: computer integration:", error, flush=True)
                failures.append(error)
        if args.only in (None, "platform"):
            from platform_doors import run as platform_checks
            try:
                if args.only == "platform":
                    from imports import run as import_checks
                    import_checks(target, page, stack, tmp, args.fixture_checkout.resolve(), "film")
                platform_checks(target, target.page(stack), stack)
            except Exception as error:
                failures.append(error)
        if args.only in (None, "build-end"):
            from build_end import run as build_end
            try:
                build_end(target, target.page(stack), stack, tmp, args.fixture_checkout.resolve())
            except Exception as error:
                print("FAIL: a build and its engine's end:", error, flush=True)
                failures.append(error)
        if failures:
            raise ExceptionGroup("Installed Android acceptance", failures)


if __name__ == "__main__":
    run()
