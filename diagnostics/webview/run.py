#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Play YouTube videos in the app's own player, on the real app path. Requires a disposable ADB target.

Installs a debug build of the app, files each test video in the app's own Parseh tree, opens it in the real video
door, taps the door's player box with a real Android touch, reads the upstream ParsehPlayer handle through the debug
WebView's DevTools, and reports per video PASS / REFUSED / FAIL with the Referer YouTube received.
"""
import argparse
from contextlib import ExitStack
import http.client
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from websockets.sync.client import connect

APP = "io.parseh.app"
APP_ORIGIN = "https://" + APP + "/"
DEFAULT_VIDEOS = ("M7lc1UVf-VE", "WhWc3b3KhnY")
REFUSAL = "the owner of this video does not allow it to be played outside YouTube"


def until(description, fn, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(.25)
    raise SystemExit("Timed out waiting for " + description)


class Device:
    def __init__(self, adb):
        self.base = adb

    def adb(self, *args, check=True, **kwargs):
        return subprocess.run([*self.base, *map(str, args)], check=check, capture_output=True, text=True,
                              timeout=120, **kwargs).stdout.strip()


class Page:
    def __init__(self, sock):
        self.sock = sock
        self.counter = 0

    def js(self, expression):
        self.counter += 1
        self.sock.send(json.dumps({"id": self.counter, "method": "Runtime.evaluate", "params": {
            "expression": expression, "returnByValue": True, "awaitPromise": True}}))
        while True:
            out = json.loads(self.sock.recv(timeout=40))
            if out.get("id") == self.counter:
                break
        if "error" in out or "exceptionDetails" in out["result"]:
            raise RuntimeError(str(out)[:800])
        return out["result"]["result"].get("value")


def file_video(device, video):
    folder = f"no_backup/parseh/youtube/videos/english/{video}"
    record = {"id": video, "url": f"https://www.youtube.com/watch?v={video}", "title": "YouTube playback probe",
              "language": "en"}
    for name, body in (("video.json", record), ("annotations.json", {"segments": []})):
        device.adb("shell", "run-as", APP, "sh", "-c", shlex.quote(f"mkdir -p {folder} && cat > {folder}/{name}"),
                   input=json.dumps(body))


def page(device, stack):
    pid = until("the app's process", lambda: device.adb("shell", "pidof", APP, check=False), 90)
    port = device.adb("forward", "tcp:0", f"localabstract:webview_devtools_remote_{pid}")
    stack.callback(device.adb, "forward", "--remove", "tcp:" + port, check=False)

    def tab():
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
                tabs = json.load(response)
        except (URLError, OSError, ValueError, http.client.HTTPException):
            return None
        return next((t for t in tabs if t.get("url", "").startswith("http://127.0.0.1:")), None)

    found = until("Parseh's page in the app's WebView", tab, 180)
    p = Page(stack.enter_context(connect(found["webSocketDebuggerUrl"], open_timeout=10, ping_interval=None,
                                         close_timeout=3, max_size=16 << 20)))
    until("the app's bridge", lambda: p.js("!!window.ParsehApp && document.readyState === 'complete'"), 90)
    return p


SAMPLE = ("(function(){var p=window.ParsehPlayer,e=document.querySelector('#novid'),b=document.querySelector('#yt'),"
          "r=b&&b.getBoundingClientRect(),d=devicePixelRatio;return {url:location.pathname,"
          "app:document.documentElement.dataset.app,own:document.documentElement.classList.contains('yta'),"
          "kind:p&&p.kind(),ready:!!p&&p.ready(),playing:!!p&&!p.paused(),time:p&&p.time(),"
          "notice:e&&!e.hidden?e.innerText:'',x:r?Math.round((r.left+r.width/2)*d):-1,"
          "y:r?Math.round((r.top+r.height/2)*d):-1}})()")


def probe_video(device, p, video):
    print(f"Testing YouTube video {video}", flush=True)
    device.adb("logcat", "-c")
    p.js(f"location.assign('/youtube/v/{video}/'); true")
    tapped, first, outcome, state, ready_at, taps = False, -1.0, "FAIL", {}, None, 0
    end = time.monotonic() + 90
    while time.monotonic() < end:
        try:
            state = p.js(SAMPLE) or {}
        except RuntimeError:
            state = {}
        if state.get("url") == f"/youtube/v/{video}/" and state.get("kind") == "youtube" and state.get("ready"):
            now = time.monotonic()
            ready_at = ready_at or now
            # YouTube's play button takes a touch a moment after its ready (seen: a tap at once was lost); a
            # second tap only if the first left the video at its start
            due = (taps == 0 and now - ready_at >= 3) or (taps == 1 and now - ready_at >= 12
                                                           and not state.get("playing") and not state.get("time"))
            if due and state["x"] > 0 and state["y"] > 0:
                device.adb("shell", "input", "tap", state["x"], state["y"])
                tapped, taps = True, taps + 1
            elif tapped and REFUSAL in (state.get("notice") or ""):
                outcome = "REFUSED"
                break
            elif tapped and state.get("playing"):
                if first < 0:
                    first = state["time"]
                if state["time"] - first >= 1.0:
                    outcome = "PASS"
                    break
        time.sleep(.5)
    log = device.adb("logcat", "-d", "-s", "ParsehPlayer:I")
    referers = sorted(set(re.findall(r"embed /embed/" + re.escape(video) + r" referer (\S+)", log)))
    transport = re.findall(r"transport (.+)", log)
    if outcome == "REFUSED" and transport:
        outcome = "FAIL"
    print(json.dumps({"video": video, "player": state, "own_player": state.get("own"),
                      "gesture": f"tapped the player box {taps}x" if tapped else "not reached",
                      "playhead": f"{first} -> {state.get('time')}" if outcome == "PASS" else "",
                      "referer": referers, "transport": transport[-3:]}), flush=True)
    return outcome, referers


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--app", type=Path, required=True, help="debug APK of the app, built against the Parseh to test")
    cli.add_argument("--serial", required=True, help="disposable target shown by adb devices")
    cli.add_argument("--sdk", type=Path, help="Android SDK (adb from its platform-tools); else adb on PATH")
    cli.add_argument("--video", action="append", help="YouTube video ID to check, repeat for multiple videos")
    args = cli.parse_args()
    videos = tuple(dict.fromkeys(args.video or DEFAULT_VIDEOS))
    if any(not re.fullmatch(r"[\w-]{11}", v, flags=re.ASCII) for v in videos):
        cli.error("a YouTube video id has 11 characters")
    adb = str(args.sdk / "platform-tools" / "adb") if args.sdk else "adb"
    device = Device([adb, "-s", args.serial])
    # The identity is significant to WebView and YouTube. Never replace an installed Parseh.
    if "package:" + APP in device.adb("shell", "pm", "list", "packages", APP).splitlines():
        raise SystemExit(f"{APP} is already present. Use a fresh disposable target.")
    provider = device.adb("shell", "dumpsys", "webviewupdate")
    version = re.search(r"Current WebView package \(name, version\): \((.+)\)", provider)
    print("WebView:", version[1] if version else "unknown", flush=True)
    with ExitStack() as stack:
        device.adb("install", "--no-incremental", "-t", args.app)
        stack.callback(device.adb, "uninstall", APP, check=False)
        device.adb("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")
        p = page(device, stack)
        until("the app's installed tree", lambda: "youtube" in device.adb(
            "shell", "run-as", APP, "ls", "no_backup/parseh", check=False))
        for video in videos:
            file_video(device, video)
        outcomes, every = [], []
        for video in videos:
            outcome, referers = probe_video(device, p, video)
            outcomes.append(outcome)
            every.append(referers)
            print(f"Playback result {video}: {outcome}, Referer {', '.join(referers) or 'not seen'}", flush=True)
        right = all(r == [APP_ORIGIN] for r in every)
        if not right:
            print("The Referer YouTube received was not", APP_ORIGIN, "for every video", flush=True)
        return 0 if "PASS" in outcomes and "FAIL" not in outcomes and right else 1


if __name__ == "__main__":
    sys.exit(main())
