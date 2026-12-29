# SPDX-License-Identifier: GPL-3.0-or-later
"""Your words, forgetting, a reset and sets of your own on the device (Parseh a0.8.4), with real touches, Android's
back and the device's own keyboard.

The device holds Parseh's fixture packs as its tests make them: the Italian-English pack grown by 420 words, 60 of
them studied by Parseh's script (tests/words_list_harness.py pack and studied), and the Persian-English pack of
tests/words_ezafe_device.py with its dictionary, a few words of it studied the same way. A computer is unpacked from
the APK's own payload and paired.

  1. Your words: "Your words (N)" on the pair's page opens the list; the app's bar (← to the pair) stays, and the
     search bar sticks under it while a finger scrolls;
  2. the search: a touch brings up the soft keyboard, which leaves the first rows in view; text typed with it finds
     the word; Persian typed with Arabic letters (ي for ی, as an Arabic keyboard writes it) finds the Persian word;
     a row's touch opens the word's page;
  3. the sheets: forget, add to a set, filters and reset each open from a touch and close with Android's back, the
     page staying; every button of theirs ends above the gesture bar;
  4. "On this device only" with the computer silent (SIGSTOP) and a change here it has not had: after the device's
     sync attempt the sheet greys it and says why;
  5. reset on every device (two presses), then Bring back: every schedule as it was;
  6. a set of your own: New set… named with the keyboard up; a word put in from its page; Add a word, its chooser
     ("Put it in a set", Android's own list picker) on the set; the card counts them; Topics names it; studying it
     starts with its first word, and says so;
  7. the fill-in in the mobile interface: "Tap a blank to choose its word." under the bank; the blank filled by
     touches; once answered the cue's translation is not shown a second time.

    tests/android/acceptance.py --serial emulator-5560 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only words-list
"""
import io
import os
import re
import signal
import subprocess
import sys
import tarfile
import time

from acceptance import APP, pair_partner, start_partner, until
from translator_device import screen_tap
from words_device import STORE, visible

Q = "code=it&gloss=en"
NAV = "innerHeight - parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--app-inset-bottom') || 0)"


def tree_for_device(checkout, tree):
    """Parseh's own fixtures, made by its own scripts in the checkout the cell checks against."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    def py(*args):
        return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=checkout, env=env, check=True,
                              capture_output=True, text=True).stdout.strip().splitlines()[-1]
    italian, persian = tree / "corpus/it-en.words.db", tree / "corpus/fa-en.words.db"
    py("tests/words_list_harness.py", "pack", italian)
    print("Italian:", py("tests/words_list_harness.py", "studied", tree / "words", italian, "it", "en", "60"),
          flush=True)
    py("tests/words_ezafe_device.py", "device", tree / "fa")
    (tree / "dict").mkdir(parents=True, exist_ok=True)
    os.replace(tree / "fa/corpus/fa-en.words.db", persian)
    os.replace(tree / "fa/dict/fa.db", tree / "dict/fa.db")
    print("Persian:", py("tests/words_list_harness.py", "studied", tree / "words", persian, "fa", "en", "12"),
          flush=True)


def put_tree(target, tree, folders=("corpus", "dict", "words")):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for folder in folders:
            for p in sorted((tree / folder).rglob("*")):
                if p.is_file():
                    info = tarfile.TarInfo(str(p.relative_to(tree)))
                    info.size, info.mtime = p.stat().st_size, int(time.time())
                    tar.addfile(info, io.BytesIO(p.read_bytes()))
    subprocess.run(["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-xf", "-", "-C", STORE],
                   input=data.getvalue(), check=True, timeout=120)


def mark(page, expression):
    assert page.js(f"(() => {{ document.querySelectorAll('[data-t]').forEach(e => e.removeAttribute('data-t'));"
                   f" const e = {expression}; if (e) e.setAttribute('data-t', '1'); return !!e; }})()"), expression
    return "[data-t]"


def keyboard_shown(target):
    # filtered on the device: the whole dump is tens of KB, asked several times a second
    return "mInputShown=true" in target.adb("shell", "dumpsys input_method | grep -m1 mInputShown", check=False)


def back(target):
    target.adb("shell", "input", "keyevent", "BACK")
    time.sleep(1)


def typed(page, text):
    """Typed into the field that has the cursor, a letter at a time, as a keyboard's commit arrives (an insertText
    input event). Not adb's `input text`: that comes as a hardware keyboard's keys, and Google's keyboard now and then
    answered the first of them so late that the page got it twice, from Android and from the keyboard ("bbanc", 29
    December 2026, on a0.8.7's build too)."""
    for letter in text:
        page.cdp("Input.insertText", text=letter)
        time.sleep(.05)
    time.sleep(1)


def sheet(target, page, opener, selector, low, name):
    """A sheet opened by a touch: its buttons' bottoms against the gesture bar's top (into `low`), then Android's
    back closes it with the page staying.

    What is drawn is measured: a sheet's body that scrolls is scrolled to its end first, and a control is cut to the
    boxes that clip it. Held sideways, the filters' last selects lie past the body's foot, hidden by its clip and
    reached by scrolling; drawn, they end above the bar."""
    path = page.js("location.pathname")
    screen_tap(target, page, opener)
    visible(page, selector, 15)
    time.sleep(.6)          # the sheet slides in
    page.js(f"""[...document.querySelectorAll('{selector}, {selector} *')].filter(e =>
        /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight)
        .forEach(e => {{ e.scrollTop = e.scrollHeight; }}); true""")
    time.sleep(.3)
    geo = page.js(f"""(() => {{ const nav = {NAV}, root = document.querySelector('{selector}');
        // only the sheet's own boxes clip: the page behind it does not hide what the sheet draws
        const drawn = e => {{ let bottom = e.getBoundingClientRect().bottom, top = e.getBoundingClientRect().top;
          for (let a = e.parentElement; a && root.contains(a) && a !== root; a = a.parentElement) {{
            if (/hidden|auto|scroll|clip/.test(getComputedStyle(a).overflowY)) {{
              const r = a.getBoundingClientRect(); bottom = Math.min(bottom, r.bottom); top = Math.max(top, r.top); }}
          }}
          return bottom > top ? bottom : null; }};
        const b = [...document.querySelectorAll('{selector} button, {selector} select, {selector} input')]
          .filter(e => e.getClientRects().length && drawn(e) !== null)
          .map(e => [e.textContent.trim().slice(0, 30) || e.tagName, Math.round(drawn(e))]);
        return {{nav: Math.round(nav), buttons: b}}; }})()""")
    under = [b for b in geo["buttons"] if b[1] > geo["nav"]]
    print(f"{name} sheet: gesture bar from {geo['nav']} px, buttons end at {geo['buttons']}", flush=True)
    if under:
        low.append((name, geo["nav"], under))
    if keyboard_shown(target):
        back(target)
    back(target)
    until(name + " sheet closed by back", lambda: not page.js(f"!!document.querySelector('{selector}')"), 5)
    assert page.js("location.pathname") == path, (name, path, page.js("location.pathname"))
    print(f"PASS: Android's back closes the {name} sheet, {path} staying", flush=True)


def rows(page):
    return page.js("[...document.querySelectorAll('[data-wl-row]')].map(r => r.dataset.wlRow)")


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    tree = tmp / "device-tree"
    tree_for_device(checkout, tree)
    target.adb("shell", "am", "force-stop", APP)
    put_tree(target, tree)
    target.open()
    page = target.page(stack)
    until("the hub", lambda: page.js("!!window.ParsehPage"))
    low = []

    # 1. Your words from the pair's page, and the sticky search bar under the app's bar.
    page.goto("/words/it-en/")
    count = page.api(f"/words/api/list?{Q}&limit=1")["counts"]["all"]
    assert visible(page, "[data-wl-open]", 30) == f"Your words ({count})", page.js(
        "document.querySelector('[data-wl-open]').textContent")
    screen_tap(target, page, "[data-wl-open]")
    until("Your words", lambda: page.js("location.pathname === '/words/it-en/list' && "
                                        "!!document.querySelector('[data-wl-row]')"), 20)
    assert page.js("document.querySelector('#wl-root').dataset.wlLayout") == "rows"
    assert page.js("document.scrollingElement.scrollWidth - innerWidth") == 0, "the list goes sideways"
    # a finger's swipe up, in the screen's pixels whichever way the device is held
    x, y0, y1 = page.js("[innerWidth / 2, innerHeight * .8, innerHeight * .35].map(v => Math.round(v * devicePixelRatio))")
    target.adb("shell", "input", "swipe", str(x), str(y0), str(x), str(y1), "300")
    time.sleep(1.2)
    bars = page.js("""(() => { const b = document.querySelector('.dk-bar'), s = document.querySelector('.wl-bar'),
        r = s.getBoundingClientRect(), hit = document.elementFromPoint(r.left + 24, r.top + r.height / 2);
        return {y: Math.round(scrollY), bar: Math.round(b.getBoundingClientRect().bottom),
          back: b.querySelector('.dk-bar-back')?.getAttribute('aria-label'), search: Math.round(r.top),
          seen: !!hit && s.contains(hit)}; })()""")
    # Under the app's bar while that shows (upright it sticks at the top); on a short screen, held sideways, the
    # app's bar scrolls away and the search bar takes the top (wordlist.js placeBar). Never behind it.
    assert bars["y"] > 200 and bars["back"].startswith("Back to the pair") and bars["seen"] \
        and abs(bars["search"] - max(0, bars["bar"])) <= 1, bars
    print(f"PASS: Your words ({count}) by a touch; scrolled by a finger, the search bar sticks "
          f"{'under the app' + chr(39) + 's bar' if bars['bar'] > 0 else 'at the top, the app' + chr(39) + 's bar scrolled away'}:",
          bars, flush=True)

    # 2. The search, with the device's keyboard.
    page.js("scrollTo(0, 0); true")
    time.sleep(.5)
    tall = page.js("Math.round(visualViewport.height)")          # before the keyboard
    sideways = page.js("innerWidth > innerHeight")
    screen_tap(target, page, "[data-wl-q]")
    until("the soft keyboard", lambda: keyboard_shown(target), 10)
    time.sleep(1)
    kb = page.js("""({vv: Math.round(visualViewport.height), focus: document.activeElement?.id,
        field: Math.round(document.querySelector('[data-wl-q]').getBoundingClientRect().bottom),
        rows: [...document.querySelectorAll('[data-wl-row]')].slice(0, 2)
          .map(r => Math.round(r.getBoundingClientRect().bottom))})""")
    kb["before"] = tall
    assert kb["focus"] == "wl-q" and kb["vv"] < tall - 150 and kb["field"] <= kb["vv"], kb
    if sideways:
        # A phone held sideways keeps about 150 px above the keyboard: the field typed into stays in view, the rows
        # are reached by scrolling (recorded, not asked).
        print("PASS: sideways, the soft keyboard is up and the search field stays in view; the first rows end at",
              kb["rows"], "of", kb["vv"], "px:", kb, flush=True)
    else:
        assert all(b <= kb["vv"] for b in kb["rows"]), kb
        print("PASS: the soft keyboard is up and the first rows stay in view:", kb, flush=True)
    typed(page, "banc")
    until("the search", lambda: rows(page) == ["banca"], 10)
    back(target)                     # the keyboard goes; the page stays
    assert not keyboard_shown(target) and page.js("location.pathname") == "/words/it-en/list"
    print("PASS: 'banc' typed, the keyboard up, finds banca", flush=True)

    page.goto("/words/fa-en/list")
    visible(page, "[data-wl-row]", 20)
    screen_tap(target, page, "[data-wl-q]")
    until("the soft keyboard", lambda: keyboard_shown(target), 10)
    # as `typed`, in Arabic letters: ي (U+064A) where Persian writes ی (U+06CC).
    page.cdp("Input.insertText", text="ديروز")
    until("the Persian search", lambda: rows(page) == ["دیروز"], 10)
    print("PASS: ديروز in Arabic letters finds دیروز", flush=True)
    back(target)

    # A row's touch opens the word's page.
    page.goto("/words/it-en/list")
    visible(page, '[data-wl-row="banca"]', 20)
    screen_tap(target, page, '[data-wl-row="banca"] a')
    until("banca's page", lambda: page.js("location.pathname") == "/words/it-en/word/banca", 15)
    print("PASS: a row's touch opens /words/it-en/word/banca", flush=True)

    # 3. The sheets, Android's back and the gesture bar.
    visible(page, "#wd-root [data-wl-forget]", 20)
    forget = "[...document.querySelectorAll('#wd-root [data-wl-forget]')].pop()"
    sheet(target, page, mark(page, forget), "[data-wl-forget-sheet]", low, "forget")
    sheet(target, page, "[data-wl-set-open]", "[data-wl-set-sheet]", low, "add to a set")
    page.goto("/words/it-en/list")
    visible(page, "[data-wl-row]", 20)
    sheet(target, page, "[data-wl-filter-open]", "[data-wl-filter-sheet]", low, "filters")
    page.goto("/words/it-en/")
    visible(page, "details.wd-settings > summary", 20)
    screen_tap(target, page, "details.wd-settings > summary")
    sheet(target, page, "[data-wd-reset]", "[data-wl-reset-sheet]", low, "reset")

    # 4. On this device only, the computer silent and a change here it has not had.
    port, computer = start_partner(stack, apk, tmp)
    pc = computer("/settings/api/devices/state", {})["this"]["name"]
    peer = pair_partner(target, page, stack, port, computer)

    def sync():
        # The time of the last good sync is the device's clock, which runs a second or two behind this computer's
        # (2.4 s on 27 December 2026, a sync of 2.5 s): wait for a newer one, never compare it with the time here.
        def good():
            ps = (page.api("/settings/api/devices/overview", {}).get("status") or {}).get("partners", {})
            return {p: (row.get("state"), row.get("last_ok") or 0) for p, row in ps.items()}
        before = good()
        page.api("/settings/api/devices/sync-now", {"partner": peer})

        def done():
            now = good()
            return now and all(state != "running" and at > before.get(p, ("", 0))[1] for p, (state, at) in now.items())
        until("a sync to its end", done, 180)
    sync()
    answer = page.api("/words/api/answer", {"code": "it", "gloss": "en", "unit": "banca",
                                            "outcome": {"form": 2, "result": "right"}})
    assert answer["ok"], answer
    pid = computer.process.pid
    os.kill(pid, signal.SIGSTOP)
    stack.callback(os.kill, pid, signal.SIGCONT)
    try:
        page.goto("/words/it-en/word/banca")
        visible(page, "#wd-root [data-wl-forget]", 20)
        start = time.monotonic()
        screen_tap(target, page, mark(page, forget))
        visible(page, "[data-wl-forget-sheet] [data-wl-where=here]", 120)
        took = time.monotonic() - start
        said = page.js("document.querySelector('[data-wl-forget-sheet]').innerText.replace(/\\s+/g, ' ')")
        assert page.js("document.querySelector('[data-wl-where=here]').disabled"), said
        assert f"Not possible now: a change made here has not reached {pc} yet: sync first." in said, said
        assert not page.js("document.querySelector('[data-wl-where=everywhere]').disabled"), said
        print(f"PASS: {pc} silent, after the device's sync attempt ({took:.1f} s) the sheet greys 'on this device "
              f"only': {said}", flush=True)
        back(target)
    finally:
        os.kill(pid, signal.SIGCONT)
    sync()

    # 5. Reset on every device, then Bring back.
    def schedules():
        return sorted(target.adb("shell", "run-as", APP, "ls", STORE + "/words/it-en/schedule").split())
    kept = schedules()
    page.goto("/words/it-en/")
    visible(page, "details.wd-settings > summary", 20)
    screen_tap(target, page, "details.wd-settings > summary")
    screen_tap(target, page, "[data-wd-reset]")
    visible(page, "[data-wl-reset-sheet] [data-wl-where=everywhere]", 30)
    screen_tap(target, page, "[data-wl-reset-sheet] [data-wl-where=everywhere]")
    assert visible(page, "[data-wl-reset-confirm]", 10) == "Yes, reset on every device"
    assert schedules() == kept, "something went before the second press"
    screen_tap(target, page, "[data-wl-reset-confirm]")
    line = visible(page, "[data-wl-reset-line] [data-wl-bring-back]", 30) and page.js(
        "document.querySelector('[data-wl-reset-line]').innerText.replace(/\\s+/g, ' ')")
    assert re.search(r"Reset on \d+ \w+: Bring back \d+ words", line), line
    print("PASS: reset on every device after a second press; the pair's page:", line, flush=True)
    start = time.monotonic()
    screen_tap(target, page, "[data-wl-reset-line] [data-wl-bring-back]")
    until("the reset line gone", lambda: not page.js("!!document.querySelector('[data-wl-reset-line]')"), 60)
    assert schedules() == kept, "a schedule did not come back"
    print(f"PASS: Bring back by a touch in {time.monotonic() - start:.1f} s, {len(kept)} schedules as before",
          flush=True)

    # 6. A set of your own.
    page.goto("/words/it-en/")
    visible(page, "[data-wl-set-new]", 20)
    screen_tap(target, page, "[data-wl-set-new]")
    visible(page, "[data-wl-new-set-sheet] [data-wl-set-new-name]", 10)
    screen_tap(target, page, "[data-wl-set-new-name]")
    typed(page, "Colours")
    back(target)                     # the keyboard goes; the sheet stays
    assert page.js("document.querySelector('[data-wl-set-new-name]')?.value") == "Colours"
    screen_tap(target, page, "[data-wl-set-new-go]")
    sid = until("the set", lambda: page.js("document.querySelector('[data-wl-set]')?.dataset.wlSet"), 15)
    known = page.api(f"/words/api/list?{Q}&stage=known&order=alpha&limit=50")["rows"]
    first = max(known, key=lambda r: r["rank"])          # the last in the curriculum's order
    page.goto("/words/it-en/word/" + first["file"])
    visible(page, "[data-wl-set-open]", 20)
    screen_tap(target, page, "[data-wl-set-open]")
    visible(page, "[data-wl-set-sheet] [data-wl-set-add]", 10)
    screen_tap(target, page, "[data-wl-set-add]")
    visible(page, "[data-wl-in-set]", 10)
    page.goto("/words/it-en/")
    visible(page, "[data-wd-add-here]", 20)
    screen_tap(target, page, "[data-wd-add-here]")
    visible(page, "[data-add-set] select[data-wl-set-choose]", 10)
    if page.js("Math.min(screen.width, screen.height) < 600"):
        # A phone's WebView offers a <select> in Android's own list dialog: its row touched for real.
        screen_tap(target, page, "[data-add-set] select[data-wl-set-choose]")

        def picker():
            target.adb("shell", "uiautomator", "dump", "/sdcard/parseh-ui.xml", check=False)
            xml = target.adb("shell", "cat", "/sdcard/parseh-ui.xml", check=False)
            target.adb("shell", "rm", "-f", "/sdcard/parseh-ui.xml", check=False)
            # the dialog's own row (a native TextView), not the page's set card behind it, which says Colours too
            for node in re.findall(r"<node [^>]*>", xml):
                if 'text="Colours"' in node and re.search(r'class="android\.widget\.(Checked)?TextView"', node):
                    return re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        x1, y1, x2, y2 = map(int, until("Colours in Android's list dialog", picker, 15).groups())
        target.adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
        time.sleep(1)
        chose = "Android's list dialog"
    else:
        # A tablet's WebView draws a dropdown that uiautomator does not see and that opens in a place of its own: the
        # choice is made on the element, as the dropdown's row makes it (not a touch).
        page.js(f"(s => {{ s.value = {sid!r}; s.dispatchEvent(new Event('change', {{bubbles: true}})); return true; }})"
                "(document.querySelector('[data-add-set] select[data-wl-set-choose]'))")
        chose = "the select element (a tablet's dropdown is not driven)"
    assert page.js("document.querySelector('[data-add-set] select').value") == sid
    assert visible(page, "[data-add-set-says]") == "It comes when you study Colours."
    screen_tap(target, page, "[data-add-q]")
    typed(page, "arancione")
    back(target)
    screen_tap(target, page, "[data-add-look]")
    visible(page, ".wd-cand [data-own]", 15)
    screen_tap(target, page, ".wd-cand [data-own]")
    typed(page, "orange")
    back(target)
    screen_tap(target, page, ".wd-cand [data-add-go]")
    words = until("arancione in Colours", lambda: (lambda w: [x["key"] for x in w] if len(w) == 2 else None)(
        page.api(f"/words/api/sets?{Q}&id={sid}")["set"]["words"]), 15)
    assert words == [first["key"], "arancione"], words
    page.goto("/words/it-en/")
    card = visible(page, "[data-wl-set]", 20)
    assert re.search(r"Colours · 2 words · 2 not studied yet", page.js(
        "document.querySelector('[data-wl-set]').innerText.replace(/\\s+/g, ' ')")), card
    topics = page.js("[...document.querySelectorAll('.wd-topic, [data-topic]')].map(e => e.textContent)").__str__()
    assert "Colours (your set)" in topics, topics
    print(f"PASS: the set Colours named with the keyboard up, {first['key']} put in from its page and arancione from Add "
          f"a word ({chose}), the card '2 words · 2 not studied yet', Topics 'Colours (your set)'",
          flush=True)
    screen_tap(target, page, "[data-wl-set-study]")
    until("the set's session", lambda: page.js("location.search") == f"?topic=set%3A{sid}"
          and page.js("window.ParsehWords?.study?.current()"), 20)
    ex = page.js("ParsehWords.study.current()")
    line = page.js("document.body.innerText.match(/Studying[^\\n]*/)?.[0]")
    # a0.8.5 adds the choice's count to the line; since rc3 it counts the set whole ("Studying: your set Colours: 2 words.")
    assert ex["unit"].split("|")[0] == first["key"] and re.fullmatch(r"Studying: your set Colours: 2 words\b[^\n]*", line), \
        (ex["unit"], line)
    print(f"PASS: Study: {line} The first word is {first['key']}, the first put in", flush=True)

    # 7. The fill-in on a phone: the bank's line, the blank by touches, the translation once.
    assert ex["form"] == 1 and page.js("!!document.querySelector('#study-stage .ex-bank')"), (ex["form"], ex["unit"])
    hint = page.js("""(() => { const b = document.querySelector('#study-stage .ex-bank'),
        h = document.querySelector('#study-stage .ex-bank-hint');
        return h && {text: h.textContent.trim(), under: h.getBoundingClientRect().top >= b.getBoundingClientRect().bottom}; })()""")
    assert hint == {"text": "Tap a blank to choose its word.", "under": True}, hint
    # the cue that shows the translation (words.js: layoutBlocks' data-wd-gloss)
    cue = page.js("document.querySelector('#study-stage [data-wd-gloss]')?.innerText.trim()")
    assert cue, "no translation in the cue"
    shown = f"document.body.innerText.split({cue!r}).length - 1"
    assert page.js(shown) == 1, page.js(shown)
    screen_tap(target, page, "#study-stage .ex-blank")
    pick = mark(page, f"[...document.querySelectorAll('button')].find(b => b.getClientRects().length && "
                      f"!b.closest('.ex-bank') && b.textContent.trim() === {first['head']!r})")
    screen_tap(target, page, pick)
    assert page.js("document.querySelector('#study-stage .ex-blank').textContent.trim()") == first["head"]
    screen_tap(target, page, "#btn-check")
    verdict = until("the verdict", lambda: page.js("document.querySelector('#study-result')?.innerText.trim()"), 10)
    time.sleep(1)
    assert verdict.startswith("Right") and page.js(shown) == 1, (verdict, page.js(shown))
    print(f"PASS: under the bank '{hint['text']}'; the blank filled by touches; '{verdict.splitlines()[0]}', and the "
          f"translation '{cue}' shown once", flush=True)

    assert not low, "buttons under the gesture bar: " + repr(low)
    print("PASS: Your words, forgetting, a reset and a set on the device", flush=True)
