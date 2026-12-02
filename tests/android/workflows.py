# SPDX-License-Identifier: GPL-3.0-or-later
"""Acceptance checks across a real Android process, WorkManager and the paired desktop."""
import hashlib
import json
import re
import shlex
import time
from urllib.parse import quote
import wave
from xml.etree import ElementTree

PACKAGE = "io.parseh.app"


def eventually(what, check, timeout=90):
    stop = time.monotonic() + timeout
    while time.monotonic() < stop:
        result = check()
        if result:
            return result
        time.sleep(.65)
    raise AssertionError("Timed out waiting for " + what)


def check_holding(page, peer, root, token):
    # A new local media unit on the temporary computer. Its ordinary pre-sync scan picks it up.
    tree, = root.glob("parseh-*/VERSION")
    name = "audio-" + token
    target = tree.parent / "youtube/videos/english" / name
    target.mkdir(parents=True)
    (target / "video.json").write_text(json.dumps(dict(id=name, kind="audio", title=name, language="en")))
    (target / "annotations.json").write_text('{"segments":[]}')
    audio = target / "media.wav"
    with wave.open(str(audio), "wb") as sound:
        sound.setparams((1, 2, 8000, 8000, "NONE", ""))
        sound.writeframes(bytes(16000))
    digest = hashlib.sha256(audio.read_bytes()).digest()
    owner = "video:english/" + name
    status = "/m/holds/api/unit?owner=" + quote(owner)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    def file_info():
        return next((f for f in page.api(status).get("files", []) if f["inner"] == "media.wav"), None)
    assert not eventually("media unit held without its sound", file_info)["here"]
    page.api("/m/holds/api/fetch-files", {"unit": owner, "inners": ["media.wav"]})
    eventually("sound fetched from the paired computer", lambda: file_info()["here"])
    assert page.api("/m/holds/api/remove", {"owners": [owner]})["answers"][owner]["ok"]
    assert not page.api(status)["here"]
    assert hashlib.sha256(audio.read_bytes()).digest() == digest
    page.api("/m/holds/api/fetch", {"owner": owner, "partner": peer, "whole": True})
    eventually("removed unit fetched again", lambda: (file_info() or {}).get("here"))
    print("PASS: held light, fetched media, removed only on device, fetched the computer’s copy again", flush=True)


def permission(target, deny):
    button = ":id/permission_deny_button" if deny else ":id/permission_allow_button"
    accepted = {"don't allow", "deny", "not now"} if deny else {"allow"}
    labels = []
    # Since Parseh a0.7.3 the app asks first, at the first pairing or sync, in its own box ("Allow
    # notifications?" with the page's sentence); Continue leads to Android's own request, Not now ends it.
    ours = {"not now"} if deny else {"continue"}
    seen = {"ours": False}
    def dialog_button():
        xml = target.adb("shell", "uiautomator dump /data/local/tmp/parseh-dialog.xml >/dev/null "
                                "&& cat /data/local/tmp/parseh-dialog.xml", check=False)
        if "<hierarchy" not in xml:
            return None
        labels.clear()
        for node in ElementTree.fromstring(xml).iter("node"):
            text = (node.get("text") or node.get("content-desc") or "").strip()
            if text:
                labels.append(text)
            in_prompt = "permissioncontroller" in node.get("package", "") or "packageinstaller" in node.get("package", "")
            label = text.replace("’", "'").casefold()
            mine = node.get("package", "") == PACKAGE and node.get("class", "").endswith("Button") and label in ours
            if node.get("enabled") == "true" and (node.get("resource-id", "").endswith(button)
                                                   or (in_prompt and label in accepted) or mine):
                return list(map(int, re.findall(r"\d+", node.get("bounds")))) + [mine]
    try:
        while True:
            a, b, c, d, mine = eventually("Android notification permission on first sent job", dialog_button, 45)
            target.adb("shell", "input", "tap", str((a+c)//2), str((b+d)//2))
            if not mine or deny:
                break
            time.sleep(1)
    except AssertionError as e:
        activity = target.adb("shell", "dumpsys", "activity", "activities")
        foreground = [line.strip() for line in activity.splitlines() if "topResumedActivity=" in line]
        raise AssertionError(f"{e}. Foreground {foreground}. Android labels {labels[-20:]}") from e


def scheduler_job(target):
    listing = target.adb("shell", "dumpsys", "jobscheduler", PACKAGE)
    for line in listing.splitlines():
        # Android 14+ includes the namespace between JOB and the uid/job-id pair.
        job = re.match(r'\s*JOB (?:#|([^ :]+):)([^/ ]+)/(\d+):.*io\.parseh\.app/androidx\.work\.impl\.background\.systemjob\.SystemJobService', line)
        if job:
            return (["-n", job[1]] if job[1] else []) + [PACKAGE, job[3]]


def check_job(target, page, stack, peer, computer, token, deny):
    page.api("/settings/api/devices/switches", {"send": True})
    computer("/settings/api/devices/switches", {"accept": False})
    assert page.js("ParsehApp.setBackgroundSync('hourly-any')") == "hourly-any"
    path = "/m/settings/jobs/"
    return_page = "/m/books/" if deny else path
    page.goto(return_page)
    title = "Android drawing " + token
    markdown = "::::latex\n\\fbox{Android $x^2+y^2=1$}\n::::\n"
    job = page.api("/__jobs/draw", dict(markdown=markdown, send_to=peer, title=title,
                                        job_meta=dict(link=path, thing=title)))["job"]["id"]
    # Parseh pages announce a successful submission with parseh:job-sent (Devkit.jobSent).
    # The shell asks for notifications on that event.
    assert page.js("window.parsehJobSent = 0; addEventListener('parseh:job-sent', () => window.parsehJobSent++); "
                   f"Devkit.jobSent({{id: {json.dumps(job)}, kind: 'draw'}}); window.parsehJobSent === 1"), \
        "the page did not dispatch parseh:job-sent"
    print("Announced the sent job with parseh:job-sent", flush=True)
    if int(target.adb("shell", "getprop", "ro.build.version.sdk")) >= 33:
        permission(target, deny)
    # The hourly worker takes over when Parseh is not open: out of recent apps (build 4 keeps it while it is there).
    from acceptance import leave_recents
    leave_recents(target)
    eventually("foreground server to stop", lambda: not target.adb("shell", "pidof", PACKAGE + ":engine", check=False))
    computer("/settings/api/devices/switches", {"accept": True})
    # Advance the periodic schedule on this emulator. Each execution still runs a real Worker.
    # WorkManager independently checks wall-clock due time even when JobScheduler is forced.
    # The suite requires a disposable emulator. Restore its original clock and network-time setting.
    auto = target.adb("shell", "settings", "get", "global", "auto_time")
    initial_time = int(target.adb("shell", "date", "+%s"))
    started = time.monotonic()
    def clock(epoch):
        target.adb("shell", "cmd", "alarm", "set-time", str(int(epoch * 1000)))
    def reset_clock():
        clock(initial_time + time.monotonic() - started)
        if auto == "null":
            target.adb("shell", "settings", "delete", "global", "auto_time")
        else:
            target.adb("shell", "settings", "put", "global", "auto_time", auto)
    target.adb("shell", "settings", "put", "global", "auto_time", "0")
    stack.callback(reset_clock)
    for attempt in range(6):
        job_args = eventually("periodic WorkManager job", lambda: scheduler_job(target))
        clock(initial_time + (attempt + 1) * 3700)
        target.adb("shell", "cmd", "jobscheduler", "run", "-f", *job_args, check=False)
        time.sleep(5)
        eventually("headless sync to finish", lambda: not target.adb("shell", "pidof", PACKAGE + ":engine", check=False))
        # The phone asked for this job. The computer's HTTP /__jobs/state
        # only covers jobs it asked for itself, even after it has rendered ours.
        saved = json.loads(target.adb("shell", "run-as", PACKAGE, "cat", "no_backup/parseh/config/sync/jobs.json"))
        record = saved["asked"][job]
        assert record["state"] != "failed", f"{title}: {record.get('reason') or record.get('say')}"
        keys = target.adb("shell", "cmd", "notification", "list").splitlines()
        key = next((key for key in keys if key.split("|")[1:4] == [PACKAGE, "1", job]), None)
        if deny:
            assert key is None, f"Android posted a notification for refused job {job}"
            if record["state"] == "done":
                assert not record.get("seen"), "worker hid the news after permission was refused"
                break
        elif record["state"] == "done" and key:
            notification = target.adb("shell", "cmd", "notification", "get", shlex.quote(key))
            assert "Drawings ready" in notification, notification
            break
    else:
        raise AssertionError(f"No headless job completion after six worker cycles: {job} "
                             f"state={record['state']}, say={record.get('say')}, notification={key}")
    if deny:
        target.open()
    else:
        from bridge_acceptance import tap
        target.adb("shell", "cmd", "statusbar", "expand-notifications")
        tap(target, "Drawings ready")
    page = target.page(stack)
    eventually("correct mobile page after reopen", lambda: page.js("location.pathname") == return_page)
    eventually("restarted server and WebView launch cookie", lambda: page.js(
        "fetch('/__jobs/list').then(r => r.ok, () => false)"))
    state = page.api("/__jobs/state?id=" + job)
    assert state["state"] == "done", state
    assert page.api("/__jobs/draw", {"look": True, "markdown": markdown})["missing"] == 0
    if deny:
        # Observe the upstream fallback after this unrelated page's own jobs.js poll.
        # A future Parseh release may add an in-page acknowledgement here.
        eventually("Books polled for finished jobs", lambda: page.js(
            "performance.getEntriesByName(location.origin + '/__jobs/news').length > 0"))
        for _ in range(15):
            queued = any(n["id"] == job for n in page.api("/__jobs/news")["news"])
            indicator = page.js("""(() => {
                const pill = document.querySelector('.pa-say');
                return pill?.getClientRects().length ? pill.innerText : '';
            })()""")
            if not queued or indicator.startswith("Done"):
                break
            time.sleep(1)
        print(f"Denied notification on Books: pending news={queued}, Activity pill={indicator!r}", flush=True)
        page.goto(path)
        eventually("completed job visible in Work sent to a computer", lambda: page.js(
            f"document.body.innerText.includes({json.dumps(title)})"))
        print("PASS: denied first-job permission, worker kept result, jobs page showed it after reopening Books", flush=True)
    else:
        assert not any(j["id"] == job for j in page.api("/__jobs/news")["news"])
        print("PASS: first-job permission, headless WorkManager, partner-rendered result and notification", flush=True)


def remote_work(target, page, stack, peer, computer, root, token, deny_notifications=False):
    check_holding(page, peer, root, token)
    check_job(target, page, stack, peer, computer, token, deny_notifications)
