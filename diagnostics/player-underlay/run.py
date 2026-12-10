#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prove the player underlay on a disposable ADB target: the picture through a see-through box, a real tap on it
starting YouTube's player, the time advancing, and the Referer YouTube received on the embed request."""
import argparse
import base64
import functools
import http.client
import http.server
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from contextlib import ExitStack

HERE = Path(__file__).resolve().parent
APP = "io.parseh.app"
DEFAULT_VIDEO = "M7lc1UVf-VE"


def run(*args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def latest(directory, marker):
    choices = [p for p in directory.iterdir() if (p / marker).is_file()]
    if not choices:
        raise SystemExit(f"Missing {marker} under {directory}")
    return max(choices, key=lambda p: tuple(map(int, re.findall(r'\d+', p.name))))


def build(sdk, work):
    tools = latest(sdk / "build-tools", "d8")
    platform = latest(sdk / "platforms", "android.jar") / "android.jar"
    classes = work / "classes"
    classes.mkdir()
    apk = work / "underlay.apk"
    run(tools / "aapt2", "link", "-I", platform, "--manifest", HERE / "AndroidManifest.xml", "-A", HERE / "assets",
        "-o", apk)
    run("java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-source", "8", "-target", "8",
        "-bootclasspath", os.pathsep.join(map(str, [tools / "core-lambda-stubs.jar", platform])), "-d", classes,
        *sorted(HERE.glob("*.java")))
    run(tools / "d8", "--min-api", "26", "--lib", platform, "--output", work, *classes.rglob("*.class"))
    with zipfile.ZipFile(apk, "a") as z:
        z.write(work / "classes.dex", "classes.dex")
    aligned = work / "aligned.apk"
    run(tools / "zipalign", "4", apk, aligned)
    key = work / "test.p12"
    run("keytool", "-genkeypair", "-alias", "probe", "-keystore", key, "-storepass", "android",
        "-keypass", "android", "-dname", "CN=Parseh underlay test", "-keyalg", "RSA", "-validity", "2")
    run(tools / "apksigner", "sign", "--ks", key, "--ks-pass", "pass:android", aligned)
    return aligned


class DevTools:
    """The smallest DevTools-protocol client: one WebSocket, text frames, events kept in order."""

    def __init__(self, port, ws_url):
        path = ws_url.split(str(port), 1)[1]
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError(head.decode(errors="replace"))
        self.next_id, self.events, self.lock = 0, [], threading.Lock()
        self.replies = {}
        threading.Thread(target=self._read, daemon=True).start()

    def _exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    def _read(self):
        self.sock.settimeout(None)
        message = b""
        try:
            while True:
                b0, b1 = self._exact(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._exact(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._exact(8))[0]
                payload = self._exact(n)
                if b0 & 0x0F in (0x8,):
                    return
                message += payload
                if b0 & 0x80:
                    data = json.loads(message)
                    message = b""
                    with self.lock:
                        (self.replies.__setitem__(data["id"], data) if "id" in data else self.events.append(data))
        except (EOFError, OSError):
            return

    def call(self, method, **params):
        with self.lock:
            self.next_id += 1
            ident = self.next_id
        body = json.dumps({"id": ident, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        n = len(body)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(body)))
        for _ in range(200):
            with self.lock:
                if ident in self.replies:
                    return self.replies.pop(ident)
            time.sleep(.05)
        raise TimeoutError(method)

    def evaluate(self, expression):
        reply = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        return reply.get("result", {}).get("result", {}).get("value")


def targets(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/json")
        return json.loads(conn.getresponse().read())
    finally:
        conn.close()


def screenshot(adb, path):
    path.write_bytes(subprocess.run([*adb, "exec-out", "screencap", "-p"], check=True, capture_output=True).stdout)
    print("screenshot", path, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--serial", required=True, help="disposable target shown by adb devices")
    cli.add_argument("--sdk", type=Path, default=os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT"))
    cli.add_argument("--video", default=DEFAULT_VIDEO, help="YouTube video ID")
    cli.add_argument("--shots", type=Path, help="folder for the screenshots")
    args = cli.parse_args()
    if not args.sdk or not re.fullmatch(r"[\w-]{11}", args.video, flags=re.ASCII):
        cli.error("Provide --sdk or ANDROID_HOME and an 11-character YouTube video id")
    adb = [str(args.sdk / "platform-tools" / "adb"), "-s", args.serial]
    installed = run(*adb, "shell", "pm", "list", "packages", APP, capture_output=True, text=True)
    if "package:" + APP in installed.stdout.splitlines():
        raise SystemExit(f"{APP} is already present. Use a fresh disposable target.")
    shots = args.shots
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="parseh-underlay-") as tmp, ExitStack() as stack:
        work = Path(tmp)
        apk = build(args.sdk, work)
        site = work / "site"
        site.mkdir()
        shutil.copy(HERE / "top.html", site / "index.html")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
            http.server.SimpleHTTPRequestHandler, directory=str(site)))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        run(*adb, "reverse", "--no-rebind", f"tcp:{port}", f"tcp:{port}")
        stack.callback(subprocess.run, [*adb, "reverse", "--remove", f"tcp:{port}"])
        run(*adb, "install", "--no-incremental", "-t", apk)
        stack.callback(subprocess.run, [*adb, "uninstall", APP])
        run(*adb, "logcat", "-c")
        log = stack.enter_context((work / "logcat.txt").open("w+"))
        cat = subprocess.Popen([*adb, "logcat", "-v", "time", "-s", "PlayerUnderlay:*"], stdout=log, text=True)
        stack.callback(cat.terminate)
        run(*adb, "shell", "am", "start", "-W", "-n", APP + "/.UnderlayActivity", "-e", "url",
            f"http://127.0.0.1:{port}/index.html", capture_output=True)

        def logged(pattern, timeout=30):
            until = time.time() + timeout
            while time.time() < until:
                log.flush()
                found = re.findall(pattern, (work / "logcat.txt").read_text())
                if found:
                    return found
                time.sleep(.5)
            return []

        found = logged(r"box px \S+ screen (\d+),(\d+) over \[Rect\((\d+), (\d+) - (\d+), (\d+)\)\] offset (\d+),(\d+)")
        if not found:
            raise SystemExit("The top page never reported its box.\n" + (work / "logcat.txt").read_text())
        bx, by, ol, ot, orr, ob, offx, offy = map(int, found[-1])
        pid = run(*adb, "shell", "pidof", APP, capture_output=True, text=True).stdout.split()[0]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            dport = sock.getsockname()[1]
        run(*adb, "forward", f"tcp:{dport}", f"localabstract:webview_devtools_remote_{pid}")
        stack.callback(subprocess.run, [*adb, "forward", "--remove", f"tcp:{dport}"])
        pages = targets(dport)
        print("DevTools targets:", [(t["type"], t["url"]) for t in pages], flush=True)
        top = DevTools(dport, next(t for t in pages if t["url"].startswith("http://127.0.0.1"))["webSocketDebuggerUrl"])
        player = DevTools(dport, next(t for t in pages if not t["url"].startswith("http://127.0.0.1"))[
            "webSocketDebuggerUrl"])
        print("player page location:", player.evaluate("location.href + ' origin ' + location.origin"), flush=True)
        player.call("Network.enable")

        # Requests for the app's own host must be answered inside the app, never on the network.
        print("app host fetch:", player.evaluate(
            "fetch('/favicon.ico').then(r => r.status + ' ' + r.statusText, e => 'error ' + e)"), flush=True)
        print("app host image:", player.evaluate(
            "new Promise(ok => { const i = new Image(); i.onload = () => ok('loaded'); "
            "i.onerror = () => ok('error'); i.src = '/apple-touch-icon.png'; })"), flush=True)
        print("player load:", player.evaluate(f"window.load({json.dumps(args.video)})"), flush=True)
        ready = None
        for _ in range(60):
            ready = player.evaluate("window.report()")
            if ready and (ready["ready"] or ready["error"] is not None):
                break
            time.sleep(.5)
        print("player before tap:", json.dumps(ready), flush=True)
        time.sleep(2)
        if shots:
            screenshot(adb, shots / "a1-before-tap.png")

        # A real Android touch on the box, then on Parseh's own button over the box.
        run(*adb, "shell", "input", "tap", bx, by)
        samples = []
        for _ in range(40):
            r = player.evaluate("window.report()")
            samples.append((round(time.time(), 2), r and r["state"], r and r["time"]))
            if r and r["state"] == 1 and r["time"] and r["time"] > 3:
                break
            time.sleep(.5)
        print("after tap (unix time, state, currentTime):", samples, flush=True)
        if shots:
            screenshot(adb, shots / "a1-playing.png")
        state_before = player.evaluate("window.report()")["state"]
        run(*adb, "shell", "input", "tap", offx + (ol + orr) // 2, offy + (ot + ob) // 2)
        time.sleep(1.5)
        print("tap on Parseh's button over the box: page taps", top.evaluate("JSON.stringify(window.layout().taps)"),
              "player state", state_before, "->", player.evaluate("window.report()")["state"], flush=True)
        print("final player report:", json.dumps(player.evaluate("window.report()")), flush=True)

        with player.lock:
            events = list(player.events)
        for e in events:
            p = e.get("params", {})
            if e["method"] == "Network.requestWillBeSent" and "/embed/" in p["request"]["url"]:
                print("requestWillBeSent", p["request"]["url"], "Referer:", p["request"]["headers"].get("Referer"),
                      "referrerPolicy:", p["request"].get("referrerPolicy"), flush=True)
                rid = p["requestId"]
                for x in events:
                    if x["method"] == "Network.requestWillBeSentExtraInfo" and x["params"]["requestId"] == rid:
                        h = x["params"]["headers"]
                        print("requestWillBeSentExtraInfo (sent on the wire)", {k: v for k, v in h.items()
                              if k.lower() in ("referer", "origin", ":authority", ":path", "sec-fetch-dest",
                                               "x-requested-with")}, flush=True)
            if e["method"] == "Network.requestWillBeSent" and f"//{APP}/" in p["request"]["url"]:
                print("app host request in DevTools:", p["request"]["url"], flush=True)
        log.flush()
        print("--- logcat PlayerUnderlay", flush=True)
        print((work / "logcat.txt").read_text(), flush=True)
        playing = [s for s in samples if s[1] == 1 and s[2]]
        ok = len(playing) >= 2 and playing[-1][2] - playing[0][2] >= 1
        print("RESULT", "PASS" if ok else "FAIL", flush=True)
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
