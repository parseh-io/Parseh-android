# SPDX-License-Identifier: GPL-3.0-or-later
"""After the answer, the study page helps as the readers do (Parseh a0.8.3): a linked computer reads the sentence
through a `translate` job, and a word the pack does not teach opens the readers' dictionary entries.

The device holds the Italian-English pack, the Italian dictionary and a corpus of sentences somebody translated, as
Parseh's tests/words_after_harness.py makes them for a device, put into the app's private store. The computer is
unpacked from the APK's own payload and paired through the real pairing, with "Accept jobs from paired devices" on.
Its translator is Parseh's made-up one of the tests (tests/fixtures/translators/fixedline.py, which runs on the
server), registered by PARSEH_TRANSLATORS: a real one would need a download. The app holds no translation model, so
the page offers no "Translate it on this device".

  1. before the answer: no live reading's button, and nothing asked of the dictionary's door, a job or a translator;
  2. after it: "Translate it on <computer>", a finger's button; a real touch brings the computer's line through the
     job, tagged, credited "on <computer>", with its translator's caution, and timed from the touch;
  3. the device's job record keeps neither the sentence nor its reading;
  4. a real touch on a word the pack does not teach (dorme) opens the dictionary's entry (dormire, to sleep), the
     sentences somebody translated that hold it, not the exercise's own, and Add to my words;
  5. "Accept jobs" off on the computer: the page says so in words, with no button for it;
  6. the computer silent (SIGSTOP, as a computer asleep or out of reach): the page gives up in words within its
     deadline of 30 s.

    tests/android/acceptance.py --serial emulator-5560 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only words-after
"""
import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import time

from acceptance import APP, pair_partner, start_partner, until
from translator_device import screen_tap
from words_device import PAIR, STORE, device_file, one_bar, visible

SENT = "Il cane dorme sul divano rosso."
FIXED = "THE FIXED LINE OF THE MADE-UP TRANSLATOR"
FIXED_SAYS = "THE MADE-UP TRANSLATOR'S OWN LINE ON ITS RELIABILITY."
ASKED = r"/\/words\/api\/(dict|live-)|\/mt\/api\/translate/"
OLD = "2026-01-10T09:00:00+00:00"


def put(target, files):
    """Files into the app's private store, streamed as a tar to the debuggable app: {path in the store: bytes}."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(content), int(time.time())
            tar.addfile(info, io.BytesIO(content))
    subprocess.run(["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-xf", "-", "-C", STORE],
                   input=data.getvalue(), check=True, timeout=60)


def mature(k):
    """Parseh's words_after.mjs SCHED.mature: a word long known, due now; k answers vary which exercise is drawn."""
    return {"head": "cane", "trans": "", "level": 1, "rank": 40, "introduced": OLD,
            "state": {"state": "review", "due": "2026-01-11T09:00:00+00:00", "step": 0, "interval": 40, "ease": 2.5,
                      "reps": 6, "lapses": 0, "last_review": OLD},
            "history": [{"at": OLD, "rating": "good", "result": "right", "before": "review", "form": 2, "ref": "",
                         "trans": ""}] * k}


def asked(page):
    return page.js(f"performance.getEntriesByType('resource').map(e => e.name).filter(n => {ASKED}.test(n))")


def mark(page, expression):
    """The element the expression finds gets data-t, so that screen_tap can find it."""
    assert page.js(f"(() => {{ document.querySelectorAll('[data-t]').forEach(e => e.removeAttribute('data-t'));"
                   f" const e = {expression}; if (e) e.setAttribute('data-t', '1'); return !!e; }})()"), expression
    return "[data-t]"


def answered(target, page):
    """A fresh study page, nothing of the live reading before the answer, then a wrong answer by real touches."""
    page.goto(PAIR + "study")
    one_bar(page, "Words · Italian")
    ex = until("an exercise", lambda: page.js("window.ParsehWords?.study?.current()"), 30)
    time.sleep(.5)
    assert not page.js("!!document.querySelector('[data-wd-live]')"), "a live reading's button before the answer"
    assert not asked(page), ("asked before the answer", asked(page))
    if ex["form"] == 5:
        screen_tap(target, page, '#study-stage .ex-option[data-correct="0"]')
    elif ex["form"] == 2:
        page.js("(() => { const i = document.querySelector('#study-stage .ex-typed-input'); i.value = 'zzz';"
                " i.dispatchEvent(new Event('input', {bubbles: true})); return true; })()")
    else:
        screen_tap(target, page, mark(page, "document.querySelector('#study-stage .ex-bank .ex-item, "
                                            "#study-stage .ex-bank button')"))
    screen_tap(target, page, "#btn-check")
    until("the live reading's place", lambda: page.js(
        "!!document.querySelector('[data-wd-live-go], [data-wd-live-why]')"), 20)
    return ex


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    assert not target.adb("shell", "run-as", APP, "ls", STORE + "/mt", check=False).strip(), \
        "the app holds a translation model"
    tree = tmp / "device-tree"
    subprocess.run([sys.executable, "-B", str(checkout / "tests/words_after_harness.py"), "device", str(tree)],
                   check=True, stdout=subprocess.DEVNULL, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    target.adb("shell", "am", "force-stop", APP)
    put(target, {str(p.relative_to(tree)): p.read_bytes()
                 for folder in ("corpus", "dict") for p in sorted((tree / folder).rglob("*")) if p.is_file()})
    target.open()
    page = target.page(stack)
    fixed = checkout / "tests/fixtures/translators/fixedline.py"
    assert fixed.is_file(), fixed
    port, computer = start_partner(stack, apk, tmp, env={"PARSEH_TRANSLATORS": str(fixed)})
    computer("/settings/api/devices/switches", {"accept": True})
    pc = computer("/settings/api/devices/state", {})["this"]["name"]
    pair_partner(target, page, stack, port, computer)
    page.goto(PAIR)
    visible(page, '[data-pack-state="current"]', 60)
    where = page.api("/words/api/live-where?code=it&gloss=en")
    assert where["send"] and [c["can"] for c in where["computers"]] == [True], where
    page.api("/words/api/settings", {"code": "it", "gloss": "en", "changes": {"direction": "comprehension"}})

    # The meaning choice of cane in the sentence that holds dorme, as words_after.mjs draws it.
    for k in range(80):
        put(target, {"words/it-en/schedule/cane.json": json.dumps(mature(k)).encode()})
        drawn = page.api("/words/api/next", {"code": "it", "gloss": "en", "filter": {}})
        if (drawn.get("unit") == "cane" and drawn.get("form") == 5
                and (drawn.get("sentence_view") or {}).get("text") == SENT):
            break
    else:
        raise AssertionError("the meaning choice of cane in its sentence was never drawn")

    # 1, 2. Before the answer nothing; after it the computer's button, and its line through the job.
    ex = answered(target, page)
    assert ex["unit"] == "cane" and ex["sentence_view"]["text"] == SENT, ex
    there = '[data-wd-live-go]:not([data-wd-live-go="here"])'
    until("the computer's button", lambda: page.js(f"!!document.querySelector({json.dumps(there)})"), 15)
    assert page.js(f"document.querySelector({json.dumps(there)}).textContent") == "Translate it on " + pc
    own = page.js("!!document.querySelector('[data-wd-live-go=\"here\"]')")
    assert not own, "Translate it on this device, with no model in the app"
    height = page.js(f"document.querySelector({json.dumps(there)}).getBoundingClientRect().height")
    assert height >= 48, height
    times = []
    for _ in range(3):
        page.js("document.querySelector('[data-wd-live-line]')?.remove(); true")
        start = time.monotonic()
        screen_tap(target, page, there)
        until("the computer's line", lambda: page.js("!!document.querySelector('[data-wd-live-line] bdi')"), 60)
        times.append(round(time.monotonic() - start, 2))
    assert page.js("document.querySelector('[data-wd-live-line] bdi').textContent") == FIXED
    by = page.js("document.querySelector('[data-wd-live-by]').textContent")
    assert by == f"Made by The made-up translator of the tests on {pc}, when you asked.", by
    assert page.js("document.querySelector('[data-wd-live-warn]').textContent") == FIXED_SAYS
    assert page.js("document.querySelector('[data-wd-live-line] .wd-machine-tag').textContent") == "A machine’s reading"
    print(f"PASS: after the answer, Translate it on {pc} ({height:.0f} px): {by!r}; touch to line {times} s "
          "(each includes the touch's own 1 s)", flush=True)

    # 3. The job's record keeps nothing of the sentence or its reading.
    time.sleep(1.5)
    record = device_file(target, "config/sync/jobs.json")
    assert record, "no job record on the device"
    jobs = []

    def walk(v):
        if isinstance(v, dict):
            if v.get("kind") == "translate" and v.get("id"):
                jobs.append(v)
            else:
                list(map(walk, v.values()))
        elif isinstance(v, list):
            list(map(walk, v))
    walk(json.loads(record))
    assert len(jobs) >= 3, len(jobs)
    assert SENT.encode() not in record and FIXED.encode() not in record, "the record keeps the sentence or its line"
    print(f"PASS: the device's job record holds {len(jobs)} translate jobs, without the sentence or its reading",
          flush=True)

    # 4. A word the pack does not teach, through the readers' door.
    screen_tap(target, page, mark(page, "[...document.querySelectorAll('#study-stage [data-wd-sentence] .wd-w')]"
                                        ".find(e => e.textContent.trim() === 'dorme')"))
    until("the readers' entries", lambda: page.js("!!document.querySelector('[data-wd-cloud] [data-wd-dict]')"), 20)
    cloud = page.js("""(() => { const c = document.querySelector('[data-wd-cloud]');
        const all = s => [...c.querySelectorAll(s)].map(e => e.textContent.trim());
        return {head: all('.wd-dict-head')[0], word: all('[data-wd-dict] .wd-cloud-word')[0],
                means: all('[data-wd-dict] .wd-cloud-means li')[0], pairs: all('[data-wd-pair] .wd-pair-src').sort(),
                credit: all('[data-wd-pairs-src]')[0], add: all('[data-wd-cloud-add]').length,
                from: all('.wd-cloud-from')[0]}; })()""")
    assert cloud == {"head": "The dictionary — not a gloss", "word": "dormire", "means": "to sleep",
                     "pairs": ["Il bambino dorme già.", "Il gatto dorme sul divano."],
                     "credit": "Tatoeba (a fixture) · CC BY 2.0 FR", "add": 1,
                     "from": "From the dictionary on this device, as a book’s reader shows it."}, cloud
    print("PASS: a touch on dorme:", cloud, flush=True)

    # 5. Accept jobs off on the computer: said in words, no button for it.
    computer("/settings/api/devices/switches", {"accept": False})
    time.sleep(16)                      # what the device last heard of the computer is used for 15 s
    answered(target, page)
    why = until("the computer's reason", lambda: page.js(
        "document.querySelector('[data-wd-live-why]')?.textContent"), 15)
    assert why == (f"{pc} does not accept jobs: turn on “Accept jobs from paired devices” in its Settings → Devices, "
                   "under Jobs."), why
    assert not page.js(f"!!document.querySelector({json.dumps(there)})"), "a button for a computer that accepts no jobs"
    print("PASS: accept jobs off:", why, flush=True)
    computer("/settings/api/devices/switches", {"accept": True})
    time.sleep(16)

    # 6. The computer silent: given up in words within the page's deadline.
    answered(target, page)
    until("the computer's button again", lambda: page.js(f"!!document.querySelector({json.dumps(there)})"), 15)
    pid = computer.process.pid
    os.kill(pid, signal.SIGSTOP)
    stack.callback(os.kill, pid, signal.SIGCONT)
    try:
        start = time.monotonic()
        screen_tap(target, page, there)
        said = until("the give-up", lambda: page.js(
            "(t => /did not answer/.test(t) && t)(document.querySelector('[data-wd-live-status]')?.textContent || '')"),
            45)
        waited = time.monotonic() - start
    finally:
        os.kill(pid, signal.SIGCONT)
    assert waited <= 35, waited
    assert said == (f"{pc} did not answer in 30 seconds: it may be off, asleep or out of reach of this device, so the "
                    "job was taken back."), said
    print(f"PASS: a silent computer, given up at {waited:.1f} s: {said}", flush=True)
