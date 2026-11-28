#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the upstream mobile player on Android WebView. Requires a disposable ADB target."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from contextlib import ExitStack

HERE = Path(__file__).resolve().parent
APP = "io.parseh.app"
DEFAULT_VIDEOS = ("M7lc1UVf-VE", "WhWc3b3KhnY")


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
    apk = work / "probe.apk"
    run(tools / "aapt2", "link", "-I", platform, "--manifest", HERE / "AndroidManifest.xml", "-o", apk)
    run("java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-source", "8", "-target", "8",
        "-bootclasspath", os.pathsep.join(map(str, [tools / "core-lambda-stubs.jar", platform])), "-d", classes, *sorted(HERE.glob("*.java")))
    run(tools / "d8", "--min-api", "26", "--lib", platform, "--output", work, *classes.rglob("*.class"))
    with zipfile.ZipFile(apk, "a") as z:
        z.write(work / "classes.dex", "classes.dex")
    aligned = work / "aligned.apk"
    run(tools / "zipalign", "4", apk, aligned)
    key = work / "test.p12"
    run("keytool", "-genkeypair", "-alias", "probe", "-keystore", key, "-storepass", "android",
        "-keypass", "android", "-dname", "CN=Parseh WebView test", "-keyalg", "RSA", "-validity", "2")
    run(tools / "apksigner", "sign", "--ks", key, "--ks-pass", "pass:android", aligned)
    return aligned


def start_server(stack, checkout, revision, work, videos, key, port):
    tree = work / "parseh"
    tree.mkdir()
    archive = work / "upstream.tar"
    run("git", "-C", checkout, "archive", "--format=tar", "-o", archive, revision)
    with tarfile.open(archive) as tar:
        tar.extractall(tree, filter="data")
    # Only test data, in the temporary copy. Serve the real player with an embeddable public video.
    for video in videos:
        item = tree / "youtube" / "videos" / "english" / video
        item.mkdir()
        (item / "video.json").write_text(json.dumps({"id": video, "url": f"https://www.youtube.com/watch?v={video}",
                                                     "title": "YouTube playback probe", "language": "en"}))
        (item / "annotations.json").write_text(json.dumps({"segments": []}))
    env = dict(os.environ, PARSEH_APP="android", PARSEH_APP_KEY=key, PARSEH_APP_PORT=str(port),
               PARSEH_APP_DEVICE="disposable-webview-probe", PARSEH_APP_NAME="WebView probe",
               PARSEH_APP_INBOX=str(work / "inbox"))
    (work / "inbox").mkdir()
    log = stack.enter_context((work / "server.log").open("w+"))
    proc = subprocess.Popen([sys.executable, "-B", "serve.py"], cwd=tree, env=env,
                            stdout=log, stderr=subprocess.STDOUT)

    def stop():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    stack.callback(stop)
    path = f"/youtube/v/{videos[0]}/"
    for _ in range(150):
        if proc.poll() is not None:
            break
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request("GET", path, headers={"Cookie": "parseh_app_key=" + key})
                resp = conn.getresponse()
                if resp.status != 200:
                    raise RuntimeError(f"Upstream player path returned HTTP {resp.status}")
                return f"http://127.0.0.1:{port}"
            finally:
                conn.close()
        except (ConnectionRefusedError, TimeoutError):
            time.sleep(.2)
    log.seek(0)
    raise SystemExit("Server did not start.\n" + log.read()[-4000:].replace(key, "[redacted]"))


def probe_video(adb, origin, key, video):
    url = f"{origin}/youtube/v/{video}/"
    print(f"Testing YouTube video {video}", flush=True)
    try:
        result = subprocess.run([*adb, "shell", "am", "instrument", "-w", "-e", "url", url, "-e", "key", key,
                                 APP + "/.PlaybackProbe"], capture_output=True, text=True, timeout=150)
    except subprocess.TimeoutExpired:
        print(f"Instrumentation timed out for {video}", flush=True)
        return "FAIL"
    print((result.stdout + result.stderr).replace(key, "[redacted]"), flush=True)
    lines = result.stdout.splitlines()
    if result.returncode == 0:
        if "INSTRUMENTATION_CODE: -1" in lines and "INSTRUMENTATION_RESULT: playback=PASS" in lines:
            return "PASS"
        if "INSTRUMENTATION_CODE: 0" in lines and "INSTRUMENTATION_RESULT: playback=REFUSED" in lines:
            return "REFUSED"
    return "FAIL"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("checkout", type=Path, help="Parseh checkout, reads its HEAD commit")
    cli.add_argument("--serial", required=True, help="disposable target shown by adb devices")
    cli.add_argument("--sdk", type=Path, default=os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT"))
    cli.add_argument("--video", action="append", help="YouTube video ID to check, repeat for multiple videos")
    args = cli.parse_args()
    videos = tuple(dict.fromkeys(args.video or DEFAULT_VIDEOS))
    if not args.sdk or any(not re.fullmatch(r"[\w-]{11}", v, flags=re.ASCII) for v in videos):
        cli.error("Provide --sdk or ANDROID_HOME and an 11-character YouTube video id")
    adb = [str(args.sdk / "platform-tools" / "adb"), "-s", args.serial]
    # The identity is significant to WebView and YouTube. Never replace an installed Parseh.
    installed = run(*adb, "shell", "pm", "list", "packages", APP, capture_output=True, text=True)
    if "package:" + APP in installed.stdout.splitlines():
        raise SystemExit(f"{APP} is already present. Use a fresh disposable target.")
    revision = run("git", "-C", args.checkout, "rev-parse", "HEAD", capture_output=True, text=True).stdout.strip()
    print("Parseh commit", revision, flush=True)
    with tempfile.TemporaryDirectory(prefix="parseh-playback-") as tmp, ExitStack() as stack:
        work = Path(tmp)
        apk = build(args.sdk, work)
        key = secrets.token_hex(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = start_server(stack, args.checkout, revision, work, videos, key, port)
        run(*adb, "reverse", "--no-rebind", f"tcp:{port}", f"tcp:{port}")
        stack.callback(subprocess.run, [*adb, "reverse", "--remove", f"tcp:{port}"])
        run(*adb, "install", "--no-incremental", "-t", apk)
        stack.callback(subprocess.run, [*adb, "uninstall", APP])
        outcomes = []
        for video in videos:
            outcome = probe_video(adb, origin, key, video)
            outcomes.append(outcome)
            print(f"Playback result {video}: {outcome}", flush=True)
        return 0 if "PASS" in outcomes and "FAIL" not in outcomes else 1


if __name__ == "__main__":
    sys.exit(main())
