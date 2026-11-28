#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Follow a real Add video transcription from an Android WebView to a paired computer and back.

Requires a disposable emulator, debug APK, adb, Chrome, and the Python and stt/ software
used by the pinned Parseh release. The default source is the short English video
"Me at the zoo". A different English clip needs its own expected words. --film exercises
the separate device-file path using a spoken film or audio file supplied by the caller.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
import tempfile
import time
import uuid

from acceptance import APP, Target, pair_partner, start_partner, until
from bridge_acceptance import tap
from workflows import permission


SAMPLE = "https://youtu.be/jNQXAC9IVRw"


def click(page, selector):
    element = "document.querySelector(" + json.dumps(selector) + ")"
    until(selector, lambda: page.js(f"!!{element}?.getClientRects().length && !{element}.disabled"))
    page.js(f"{element}.click(); true")


def send_from_add_video(target, page, stack, args):
    page.goto("/m/videos/add/")
    next_button = "#flow [data-dk=next]"
    if args.film:
        name = uuid.uuid4().hex[:8] + args.film.suffix.lower()
        dest = "/sdcard/Download/" + name
        target.adb("push", str(args.film.resolve()), dest)
        stack.callback(target.adb, "shell", "rm", "-f", dest, check=False)
        target.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                   "-d", "file://" + dest)
        click(page, "#src [data-v=file]")
        click(page, "#choose-film")
        tap(target, "Show roots")
        tap(target, "Downloads")
        tap(target, name)
        until("file copied into Parseh", lambda: page.js(
            "document.querySelector('#film-send .af-sendline')?.textContent.includes('is in')"))
    else:
        click(page, "#src [data-v=youtube]")
        page.js(f"const u = document.querySelector('#v-url'); u.value = {json.dumps(args.url)};"
                "u.dispatchEvent(new Event('input', {bubbles: true})); true")
        click(page, next_button)
    until("language step", lambda: page.js("!!document.querySelector('#s-lang.dk-shown')"))
    page.js("const l = document.querySelector('#v-lang'); l.value = 'en'; "
            "l.dispatchEvent(new Event('change', {bubbles:true})); true")
    click(page, next_button)
    click(page, '#job[aria-disabled="false"]')
    click(page, ".dk-send-more summary")
    click(page, ".dk-send-more [data-v=" + json.dumps(args.model) + "]")
    click(page, ".dk-send-sheet .dk-sheet-foot .dk-primary")
    if int(target.adb("shell", "getprop", "ro.build.version.sdk")) >= 33:
        permission(target, False)
    jobs = until("job created by the mobile send sheet", lambda: page.api("/__jobs/list")["jobs"])
    job, = jobs
    assert job["args"]["model"] == args.model and job["meta"]["link"] == "/m/videos/add/", job
    return job


def check_result(page, computer, peer, job, args):
    jid = job["id"]
    last = None
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        state = page.api("/__jobs/state?id=" + jid)
        phase = state["state"], state["stage"], state["say"]
        if last != phase:
            print("Phone:", *phase, flush=True)
            last = phase
        assert state["state"] not in ("failed", "cancelled"), state["reason"]
        if state["state"] == "done":
            break
        if state["stage"] == "person":
            activity = computer("/__activity")
            task = next((row for row in activity["running"] if row["id"] == "job-" + jid), {})
            raise AssertionError("Desktop requested manual recording: " + (task.get("stage") or state["say"]))
        time.sleep(2)
    else:
        raise AssertionError(f"Timed out waiting for the phone's job. Last state {last}")
    assert state["taken_by"] == peer
    until("transcript in the Add video draft", lambda: page.js(
        "!!document.querySelector('#v-tr').value && !document.querySelector('#job-took').hidden"))
    result = page.api("/__jobs/transcript?id=" + jid)
    assert page.js("document.querySelector('#v-tr').value") == result["text"]
    assert result["lines"] > 0 and result["words"]["count"] > 0 and result["words"]["token"], result["words"]
    print(f"Add video received {result['lines']} lines and {result['words']['count']} timed words", flush=True)
    for expected in args.expect:
        assert expected.casefold() in result["text"].casefold(), f"Expected {expected!r} in the returned speech"
    next_button = "#flow [data-dk=next]"
    click(page, next_button)
    click(page, "#gl [data-v=none]")
    until("blank-gloss confirmation", lambda: page.js("!!document.querySelector('#s-empty.dk-shown')"))
    click(page, next_button)
    href = until("added video on the shelf", lambda: page.js("document.querySelector('#r-open')?.getAttribute('href')"), 90)
    assert href.startswith("/youtube/v/"), href
    page.goto(href)
    until("saved video in the mobile player", lambda: page.js("!!window.ParsehPlayer && !!window.ParsehApp"))
    print(f"PASS: {job['kind']} via {args.model}, {result['lines']} lines and "
          f"{result['words']['count']} timed words returned, added to the shelf and opened", flush=True)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--stt-root", type=Path, required=True, help="Parseh stt/ with its compatible runtime and model")
    parser.add_argument("--model", default="large-v3-turbo")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--url", default=SAMPLE)
    sources.add_argument("--film", type=Path)
    parser.add_argument("--expect", nargs="+", help="words that should be recognized in the English speech")
    parser.add_argument("--timeout", type=int, default=900, help="maximum seconds to wait after sending")
    args = parser.parse_args()
    if not args.expect:
        if args.film or args.url != SAMPLE:
            parser.error("--expect is required with a different source")
        args.expect = ["elephant", "cool"]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.model) or args.model in (".", ".."):
        parser.error("invalid model name")
    model = args.stt_root / "models" / args.model
    if not model.is_dir() or not (args.stt_root / "runtime").is_dir():
        parser.error("the chosen runtime and model must be installed in --stt-root")
    if args.film and not args.film.is_file():
        parser.error("--film must be a readable spoken media file")
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parseh-android-speech-")))
        apk = Path(shutil.copyfile(args.app, root / "tested.apk"))
        target.adb("install", "-t", str(apk))
        stack.callback(target.adb, "uninstall", APP, check=False)

        def prepare(tree):
            shutil.copytree(args.stt_root / "runtime", tree / "stt/runtime")
            shutil.copytree(model, tree / "stt/models" / args.model)

        port, computer = start_partner(stack, apk, root, prepare)
        computer("/settings/api/devices/switches", {"accept": True})
        target.open()
        page = target.page(stack)
        assert page.js("ParsehApp.setBackgroundSync('open-only')") == "open-only"
        peer = pair_partner(target, page, stack, port, computer)
        page.api("/settings/api/devices/switches", {"send": True})
        kind = "transcribe" if args.film else "record-transcribe"
        computer_info, = page.api(f"/__jobs/who?kind={kind}&lang=en&model={args.model}")["partners"]
        assert computer_info["id"] == peer and computer_info["can"] is True, computer_info
        assert args.model in computer_info["caps"]["whisper"], computer_info
        if not args.film:
            assert computer_info["caps"]["recorder"], "Chrome is required on the computer"
        print(f"Paired with the APK's computer payload, using {args.model}", flush=True)
        job = send_from_add_video(target, page, stack, args)
        assert job["kind"] == kind
        check_result(page, computer, peer, job, args)


if __name__ == "__main__":
    run()
