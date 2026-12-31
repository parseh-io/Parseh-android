# SPDX-License-Identifier: GPL-3.0-or-later
"""What a person does first in the app, on the device, with real touches and Android's back (docs/phone-check.md).

The device holds Parseh's own fixtures, made by its own scripts in the checkout the cell checks against, and nothing
of the owner's: tests/vocab_harness.py's books and videos, tests/dictdoor_harness.py's small dictionaries, a text of
two sentences kept by lib/texts.py, and OPUS-MT's English → Chinese model, one of those the release check already
needs: the smallest, since the app rightly refuses one the device has no free memory for (29 December 2026: the
English → Italian model asks 641 MB, the emulator had 612).

  book      (step 4)  a word touched in a book's reader opens its cloud, which stays; another word moves it; a touch
                      beside it, and Android's back, close it with the page staying;
  video     (step 9)  a film plays after a touch on its picture, and from a line that is touched;
  dictionary (step 5) the hub's Dictionary door, a form looked up, its entry with its source; back goes up to
                      the language's search, then to the door;
  texts     (step 6)  the hub's Texts shelf, a text, a chunk's gloss in its sheet; back closes the sheet, then goes up;
  translation (8)     the app's own translator (:translator) turns a sentence into Chinese, twice the same;
  network   (step 13) a computer paired over the device's own network (10.0.2.2, no adb reverse); in airplane mode the
                      app answers and says the computer could not be reached; with the network back the sync goes through.

Each part runs even when one before it failed; every failure is said, and any of them makes the suite red.

    tests/android/acceptance.py --serial emulator-5564 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only reading-device
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from acceptance import APP, document, pair_partner, start_partner, until
from pages_a085_device import harness
from translator_device import later, screen_tap
from words_device import STORE, visible
from words_list_device import back, keyboard_shown, put_tree, typed

MODEL = "opus-mt-en-zh"
MODELS = Path(os.environ.get("PARSEH_OPUSMT_DIST")
              or Path(__file__).resolve().parents[3] / "Parseh-translator-models/dist")
TEXT = """
import sys
sys.path[:0] = ["lib", "youtube/lib", "markdown/app"]
import texts
texts.STORE = sys.argv[1]
kept = texts.new_text("Il gatto dorme. Il cane corre.", "it", "en", title="Two animals")
texts.keep_sentence("it", "en", "Il gatto dorme.", {"by": "parseh", "chunks": [
    {"fa": "Il gatto", "en": "the cat"}, {"fa": "dorme.", "en": "is asleep"}]}, None)
print(kept["id"])
"""


def model_tree(tree):
    """The model as the Reading help leaves it: its files, and the record of the direction that was got."""
    source, folder = MODELS / MODEL, tree / "mt/opusmt" / MODEL
    assert (source / "encoder_model.int8.onnx").is_file(), f"no OPUS-MT model at {source} (set PARSEH_OPUSMT_DIST)"
    folder.mkdir(parents=True)
    for file in source.iterdir():
        (folder / file.name).symlink_to(file)
    (folder.parent / "directions.json").write_text(json.dumps(
        {"en-zh": {"model": MODEL, "got": time.strftime("%Y-%m-%d")}}))


def put_model(target, tree):
    """Streamed, not built in memory: about 320 MB."""
    with subprocess.Popen(["tar", "--format=ustar", "-C", str(tree), "-chf", "-", "mt"], stdout=subprocess.PIPE) as tar:
        subprocess.run(["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-xf", "-", "-C", STORE],
                       stdin=tar.stdout, check=True, timeout=600)
    assert tar.returncode == 0, tar.returncode


def there(page, expression):
    """`expression` in the page; False while the page is changing under the question."""
    try:
        return page.js(expression)
    except RuntimeError as error:
        if "context" not in str(error).lower() and "navigat" not in str(error).lower():
            raise
        return False


def at(page, pattern, timeout=30):
    """The page whose path fits, loaded, with the app's bridge."""
    return until(f"the page {pattern}", lambda: there(
        page, f"/^{pattern.replace('/', chr(92) + '/')}$/.test(location.pathname) && document.readyState === 'complete' "
              "&& !!window.ParsehPage && location.pathname"), timeout)


def touch(target, point):
    """A touch at a point of the page's window (CSS px and the pixel ratio), with nothing scrolled first."""
    x, y, ratio = point
    target.adb("shell", "input", "tap", str(round(x * ratio)), str(round(y * ratio)))
    time.sleep(.6)


def door(target, page, path):
    page.goto("/")
    visible(page, f'a.m-door[href="{path}"]')
    screen_tap(target, page, f'a.m-door[href="{path}"]')
    at(page, path)


def cloud(page):
    return page.js("(() => { const c = document.getElementById('cloud');"
                   " return c && !c.hidden && c.getClientRects().length ? c.innerText.replace(/\\s+/g, ' ').trim() : ''; })()")


def book(target, page, path):
    page.goto(path)
    until("the reader", lambda: page.js("!!document.querySelector('.p1 .w') && !!document.getElementById('hovermode')"), 60)
    time.sleep(2)            # the page's own questions on opening are answered, and move nothing under the touch
    page.js("document.querySelector('.pf-bar .pf-stay')?.click(); "
            "document.body.classList.contains('hovermode') || document.getElementById('hovermode').click(); true")
    assert page.js("document.body.classList.contains('hovermode')"), "glosses in a cloud did not turn on"
    assert not cloud(page)
    screen_tap(target, page, ".p1 .w")
    first = until("the word's cloud", lambda: cloud(page), 10)
    assert "nowhere in the world" in first, first
    time.sleep(3)
    assert cloud(page) == first, ("the cloud did not stay", cloud(page))
    print(f"PASS: a word touched in a book opens its cloud, still open 3 s later: {first[:60]!r}", flush=True)

    # another word that the finger can reach, as the page stands
    other = page.js("""(() => { for (const w of [...document.querySelectorAll('.p1 .w')].slice(1)) {
        const r = w.getClientRects()[0]; if (!r) continue;
        const x = r.left + r.width / 2, y = r.top + r.height / 2;
        if (y < 0 || y > innerHeight) continue;
        if (document.elementFromPoint(x, y)?.closest('.p1 .w') === w && w.dataset.c !== '0')
            return [x, y, devicePixelRatio]; }
        return null; })()""")
    assert other, "no second word in reach beside the cloud"
    touch(target, other)
    second = until("the other word's cloud", lambda: (lambda now: now if now and now != first else None)(cloud(page)), 10)
    print(f"PASS: another word moves the cloud: {second[:60]!r}", flush=True)

    # A bare place of the page, 24 px or more from anything a finger can press: Android gives a touch closer than that
    # to the button (on a phone held sideways, 5 px under the bar's back button, the book was left).
    point = page.js("""(() => { const press = [...document.querySelectorAll('a, button, input, select, textarea, .w, .wd, .lab, #cloud')]
            .map(e => e.getBoundingClientRect()).filter(r => r.width && r.height);
        for (let y = innerHeight * .2; y < innerHeight * .85; y += 9)
            for (let x = 6; x < innerWidth; x += 9) { const e = document.elementFromPoint(x, y);
                if (e && e.closest('main') && !e.closest('.w, .wd, .row, .lab, #cloud, a, button, input, select, textarea')
                    && press.every(r => Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom)) >= 24))
                    return [x, y, devicePixelRatio]; }
        return null; })()""")
    assert point, "nowhere beside the cloud to touch"
    touch(target, point)
    until("the cloud closed by a touch beside it", lambda: not cloud(page), 10)
    assert page.js("location.pathname") == path, ("the touch beside the cloud left the book", page.js("location.pathname"))
    print("PASS: a touch beside the cloud closes it", flush=True)

    screen_tap(target, page, ".p1 .w")
    until("the word's cloud again", lambda: cloud(page), 10)
    back(target)
    until("the cloud closed by back", lambda: not cloud(page), 10)
    assert page.js("location.pathname") == path, page.js("location.pathname")
    print("PASS: Android's back closes the cloud, the book staying", flush=True)


def video(target, page, path):
    page.goto(path)
    until("the film ready", lambda: page.js("!!document.querySelector('video#film') && !!window.ParsehPlayer?.ready() "
                                            "&& document.querySelectorAll('#segs .seg').length >= 3"), 60)
    time.sleep(1)
    state = "(() => { const f = document.getElementById('film'); return [f.paused, f.currentTime]; })()"
    paused, now = page.js(state)
    assert paused and now < .1, ("the film was not waiting at its start", paused, now)
    screen_tap(target, page, "#film")
    until("the film playing", lambda: (lambda s: not s[0] and s[1] > .3)(page.js(state)), 15)
    print("PASS: a touch on the picture plays the film", flush=True)
    page.js("ParsehPlayer.pause(); ParsehPlayer.seek(0); true")
    until("the film held at its start", lambda: (lambda s: s[0] and s[1] < .1)(page.js(state)), 10)
    screen_tap(target, page, '#segs .seg[data-i="2"] .lab')       # its caption starts at 4 s, in a film of 8
    began = until("the film playing from the line", lambda: (lambda s: s[1] if not s[0] and s[1] > 3.7 else None)(page.js(state)), 15)
    until("the touched line lit", lambda: page.js("document.querySelector('#segs .seg.on-air')?.dataset.i") == "2", 5)
    print(f"PASS: a line touched plays the film from it ({began:.1f} s) and is lit", flush=True)
    page.js("ParsehPlayer.pause(); true")


def dictionary(target, page):
    door(target, page, "/dictionary/")
    card = '[data-dd-lang="it"] '
    visible(page, card + 'input[name="q"]')
    screen_tap(target, page, card + 'input[name="q"]')
    typed(page, "case")
    assert page.js(f"document.querySelector('{card}input[name=\"q\"]').value") == "case"
    if keyboard_shown(target):
        back(target)         # puts the keyboard away, the page staying
    screen_tap(target, page, card + 'button[type="submit"]')
    at(page, "/dictionary/it/")
    hit = visible(page, ".dd-hits a.dd-head")
    said = page.js("document.querySelector('.dd-hits').innerText.replace(/\\s+/g, ' ').trim()")
    assert "casa" in said, (hit, said)
    print(f"PASS: the Dictionary door opens from the hub and finds the word of a form: {said[:70]!r}", flush=True)
    screen_tap(target, page, ".dd-hits a.dd-head")
    at(page, "/dictionary/it/e/[^/]+")
    senses = visible(page, ".dd-senses")
    whole = page.js("document.querySelector('.dd-main').innerText")
    assert "Edificio destinato ad abitazione" in senses, senses
    assert "Italian Wiktionary" in whole and "CC BY-SA" in whole, whole[-400:]
    print("PASS: the entry has its definition, its source and its licence", flush=True)
    # Back is up, to the page the bar's ← names (lib/appbridge.js up()), never two steps at once.
    back(target)
    at(page, "/dictionary/it/")
    back(target)
    at(page, "/dictionary/")
    print("PASS: Android's back goes from the entry to its language's search, and from there to the Dictionary door", flush=True)


def texts(target, page, tid):
    door(target, page, "/texts/")
    card = f'.tx-card[href$="/{tid}/"]'
    assert "Two animals" in visible(page, card)
    screen_tap(target, page, card)
    path = at(page, f"/texts/[^/]+/{tid}/")
    visible(page, ".tx-c")
    print("PASS: the Texts shelf opens from the hub, and a text from it", flush=True)
    screen_tap(target, page, ".tx-c")
    shown = visible(page, ".tx-sheet:not([hidden])", 10)
    assert "Il gatto" in shown and "the cat" in shown, shown
    back(target)
    until("the sheet closed by back", lambda: page.js("!document.querySelector('.tx-sheet:not([hidden])')"), 10)
    assert page.js("location.pathname") == path, page.js("location.pathname")
    print("PASS: a chunk touched opens its gloss, and Android's back closes it with the text staying", flush=True)
    back(target)
    at(page, "/texts/")
    print("PASS: Android's back goes from the text to its shelf", flush=True)


def translation(target, page):
    page.goto("/m/settings/reading/")
    until("Parseh's translation seam", lambda: page.js("!!window.ParsehMT"), 30)
    lines = []
    for _ in range(2):
        ok, got = later(page, "ParsehMT.reading('en', 'zh', 'The children are reading a book in the garden.').then(r => [r.text, r.by.provider])")
        assert ok and got[1] == "opusmt", got
        lines.append(got[0])
    assert "书" in lines[0] and lines[0] == lines[1], lines
    assert target.adb("shell", "pidof", APP + ":translator", check=False), "no translator process"
    print(f"PASS: the app's own translator, on the device, twice the same: {lines[0]!r}", flush=True)


def network(target, page, stack, apk, tmp):
    airplane = lambda state: target.adb("shell", "cmd", "connectivity", "airplane-mode", state)
    kind = lambda: page.js("ParsehApp.network()")
    devices = "/settings/api/devices/"
    until("the device's network", lambda: kind() != "none", 60)
    port, computer = start_partner(stack, apk, tmp)
    peer = pair_partner(target, page, stack, port, computer, host="10.0.2.2")
    status = lambda: page.api(devices + "overview", {})["status"]["partners"].get(peer, {})
    idle = lambda s: s if s.get("state") == "idle" and s.get("last_ok") and not s.get("last_error") else None
    before = until("the first sync over the device's network", lambda: idle(status()), 120)["last_ok"]
    print("PASS: paired and synced over the device's own network", flush=True)

    stack.callback(airplane, "disable")
    airplane("enable")
    try:
        until("no network on the device", lambda: kind() == "none", 60)
        missed = document(computer, "Written while the device was away")
        page.api(devices + "sync-now", {"partner": peer})
        until("the sync that failed", lambda: (lambda s: s.get("state") != "running" and s.get("last_error"))(status()), 90)
        page.goto("/m/settings/devices/")
        said = visible(page, f'#as-devices [data-partner="{peer}"] [data-sync-failed]', 60)
        assert re.search(r"could not be reached|did not answer", said), said
        print(f"PASS: with the network off the app answers and says so: {said!r}", flush=True)
    finally:
        airplane("disable")
    until("the device's network again", lambda: kind() != "none", 120)
    page.api(devices + "sync-now", {"partner": peer})
    until("a sync after the network came back",
          lambda: (lambda s: s and s["last_ok"] > before)(idle(status())), 120)
    until("the document written meanwhile", lambda: page.js(
        f"fetch('/studio/api/docs/{missed}').then(r => r.status === 200)"), 60)
    print("PASS: with the network back the sync goes through and brings what was missed", flush=True)


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    made = json.loads(harness(checkout, "tests/vocab_harness.py", "build", tmp / "vocab"))
    tree = tmp / "reading-tree"
    tree.mkdir()
    harness(checkout, "tests/dictdoor_harness.py", "fixture", tree / "dict")
    tid = subprocess.run([sys.executable, "-B", "-c", TEXT, str(tree / "texts")], cwd=checkout, check=True,
                         capture_output=True, text=True,
                         env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")).stdout.split()[-1]
    model_tree(tree)
    target.adb("shell", "am", "force-stop", APP)
    put_tree(target, tmp / "vocab/root", ("books", "youtube"))
    put_tree(target, tree, ("dict", "texts"))
    put_model(target, tree)
    shutil.rmtree(tree)
    target.open()
    page = target.page(stack)
    failures = []
    for name, part in (
            ("a word's cloud in a book", lambda: book(target, page, made["multi_fa"])),
            ("a video", lambda: video(target, page, f"/youtube/v/{made['fa_macro']}/")),
            ("the Dictionary door", lambda: dictionary(target, page)),
            ("the Texts shelf", lambda: texts(target, page, tid)),
            ("a translation on the device", lambda: translation(target, page)),
            ("the network off and on", lambda: network(target, page, stack, apk, tmp / "partner"))):
        try:
            part()
        except Exception as error:
            print(f"FAIL: {name}: {type(error).__name__}: {error}", flush=True)
            failures.append(error)
            target.open()     # the parts after it start from the app in front
    if failures:
        raise ExceptionGroup("Reading on the device", failures)
