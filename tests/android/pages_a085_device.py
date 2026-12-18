# SPDX-License-Identifier: GPL-3.0-or-later
"""What Parseh a0.8.5 adds to the app's pages, on the device, with real touches and Android's back.

The device holds Parseh's own fixtures, made by its own scripts in the checkout the cell checks against:
tests/words_translit_harness.py's Persian-English pair (its sentence «با این کار احساس می‌کنم کنارت هستم.» and its
dictionary) and tests/vocab_harness.py's books and videos.

  1. the Words pages' bar (lib/appbar.js): the pair's page says "Words · <its language>", Your words "Your words",
     studying "Study"; every page under a pair has ← and ⌂, and the ← of Your words, touched, goes to the pair;
  2. the line under a Persian sentence: "Written | Spoken" turns it, the choice is kept across a reload; a touch on a
     marked word opens its sheet of readings inside the screen and above the gesture bar, and Android's back closes
     it with the page staying;
  3. the Vocabulary door in the ⚙ panel, a book's reader and a video's player: the first thing of the panel's first
     theme; touched, the list comes up as a sheet with its words, its last word above the gesture bar; Android's back
     takes it down with the page staying; a word touched takes it down and lights the word's place.

    tests/android/acceptance.py --serial emulator-5564 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only a085-pages
"""
import json
import os
import shutil
import subprocess
import sys
import time

from acceptance import APP, until
from translator_device import screen_tap
from words_cards_device import fresh
from words_device import visible
from words_list_device import NAV, back, put_tree


def harness(checkout, *args):
    out = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=checkout, check=True, capture_output=True,
                         text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")).stdout.strip()
    return out.splitlines()[-1] if out else ""


def bar(page):
    return page.js("""(() => { const b = document.querySelector('.dk-bar'); if (!b) return null;
        const t = b.querySelector('.dk-bar-title');
        return {title: t ? t.innerText.trim() : '', back: !!b.querySelector('[data-dk-bar-item="back"]'),
                home: !!b.querySelector('[data-dk-bar-item="home"]')}; })()""")


def bar_says(page, path, want, home=True):
    page.goto(path)
    said = until(f"the bar of {path}", lambda: (lambda b: b if b and b["title"] else None)(bar(page)), 30)
    assert want(said["title"]), (path, said)
    assert said["back"] and said["home"] == home, (path, said)
    print(f"PASS: {path}: the bar says {said['title']!r}, ← {'and ⌂' if home else 'alone'}", flush=True)
    return said


def bars(target, page):
    bar_says(page, "/words/fa-en/", lambda t: t.startswith("Words ·") and "Persian" in t)
    bar_says(page, "/words/fa-en/list", lambda t: t == "Your words")
    screen_tap(target, page, '.dk-bar [data-dk-bar-item="back"]')
    until("the pair's page from Your words' ←",
          lambda: page.js("location.pathname") == "/words/fa-en/" and (bar(page) or {}).get("title", "").startswith("Words ·"), 20)
    print("PASS: Your words' ←, touched, goes to the pair", flush=True)
    bar_says(page, "/words/fa-en/study", lambda t: t in ("Study", "Cram"))


def line(target, page):
    until("an exercise with its line", lambda: page.js(
        "!!document.querySelector('#study-stage [data-wd-line] .wd-lw') && !!document.querySelector('.wd-sound-switch')"), 30)
    sound = "document.querySelector('#study-stage [data-wd-line]').getAttribute('data-wd-line-sound')"
    text = "document.querySelector('#study-stage [data-wd-line]').innerText.trim()"
    written = page.js(text)
    assert page.js(sound) == "written", page.js(sound)
    screen_tap(target, page, '.wd-sound-switch [data-wd-sound="spoken"]')
    until("the line as spoken", lambda: page.js(sound) == "spoken", 10)
    spoken = page.js(text)
    pressed = page.js("document.querySelector('.wd-sound-switch [data-wd-sound=\"spoken\"]').getAttribute('aria-pressed')")
    assert pressed == "true" and spoken != written, (pressed, written, spoken)
    print(f"PASS: Written | Spoken by a touch: {written!r} → {spoken!r}", flush=True)
    time.sleep(1.5)       # the choice is posted to the pair
    page.goto("/words/fa-en/study")
    until("the line again", lambda: page.js("!!document.querySelector('#study-stage [data-wd-line] .wd-lw')"), 30)
    assert page.js(sound) == "spoken", page.js(sound)
    print("PASS: Spoken is kept across a reload", flush=True)
    screen_tap(target, page, '.wd-sound-switch [data-wd-sound="written"]')
    until("the line as written", lambda: page.js(sound) == "written", 10)

    # a marked word's sheet of readings
    assert page.js("!!document.querySelector('#study-stage [data-wd-line] .wd-lw-more')"), page.js(text)
    path = page.js("location.pathname + location.search")
    screen_tap(target, page, "#study-stage [data-wd-line] .wd-lw-more")
    visible(page, ".wd-line-pop", 10)
    time.sleep(.4)
    geo = page.js(f"""(() => {{ const r = document.querySelector('.wd-line-pop').getBoundingClientRect();
        return {{left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top),
                 bottom: Math.round(r.bottom), width: innerWidth, nav: Math.round({NAV}),
                 text: document.querySelector('.wd-line-pop').innerText.replace(/\\s+/g, ' ').trim()}}; }})()""")
    print(f"the readings' sheet: {geo}", flush=True)
    assert geo["left"] >= 0 and geo["right"] <= geo["width"] and geo["top"] >= 0 and geo["bottom"] <= geo["nav"], geo
    print("PASS: a marked word, touched, opens its readings inside the screen and above the gesture bar", flush=True)
    back(target)
    deadline = time.time() + 5
    while time.time() < deadline and page.js("!!document.querySelector('.wd-line-pop')"):
        time.sleep(.2)
    now = page.js("location.pathname + location.search")
    still = page.js("!!document.querySelector('.wd-line-pop')")
    assert not still and now == path, f"Android's back: the readings' sheet {'still open' if still else 'closed'}, " \
                                      f"the page {now!r} (was {path!r})"
    print(f"PASS: Android's back closes the readings' sheet, {path} staying", flush=True)


def vocab(target, page, where, group, words, ready):
    page.goto(where)
    until(f"{where} ready", lambda: page.js(ready), 60)
    time.sleep(.8)
    assert page.js("document.documentElement.getAttribute('data-app')") == "android"
    gear = "[data-parseh-gear]"
    visible(page, gear, 20)
    screen_tap(target, page, gear)
    until("the ⚙ panel", lambda: page.js("!!document.querySelector('.pg-panel:not([hidden]), .pg-sheet:not([hidden])')"), 10)
    time.sleep(.5)
    index = f'.pg-irow[data-pg-index="{group}"]'
    if page.js(f"!!document.querySelector('{index}')?.getClientRects().length"):
        screen_tap(target, page, index)
        time.sleep(.6)
    first = page.js(f"""(() => {{ const s = document.querySelector('[data-pg-group="{group}"]');
        const b = s ? [...s.querySelectorAll('button')].filter(b => b.getClientRects().length) : [];
        b[0]?.setAttribute('data-t-vocab', '1');
        return b.length ? b[0].textContent.trim().replace(/\\s+/g, ' ').slice(0, 30) : ''; }})()""")
    assert first.startswith("Vocabulary"), (where, first)
    assert page.js("document.querySelectorAll('[data-pg-group=\"interface\"]').length") == 0
    screen_tap(target, page, "[data-t-vocab]")
    opened = ".vocab-wrap:not([hidden]) .vocab-panel"
    until("the list's words", lambda: page.js(
        f"!!document.querySelector('{opened}') && document.querySelectorAll('.vocab-wrap .vr').length >= {words}"), 15)
    time.sleep(.6)
    page.js("""[...document.querySelectorAll('.vocab-wrap, .vocab-wrap *')].filter(e =>
        /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight)
        .forEach(e => { e.scrollTop = e.scrollHeight; }); true""")
    time.sleep(.3)
    geo = page.js(f"""(() => {{ const go = [...document.querySelectorAll('.vocab-wrap .vr-go')].filter(e => e.getClientRects().length);
        const last = go[go.length - 1].getBoundingClientRect(), w = document.querySelector('.vocab-wrap');
        return {{sheet: w.classList.contains('lp-sheet'), words: document.querySelectorAll('.vocab-wrap .vr').length,
                 last: Math.round(last.bottom), nav: Math.round({NAV})}}; }})()""")
    print(f"{where}: ⚙ → {first!r}: {geo}", flush=True)
    assert geo["sheet"] and geo["last"] <= geo["nav"], geo
    print(f"PASS: {where}: «Vocabulary» first in the ⚙ panel's first theme; its sheet holds {geo['words']} words, "
          f"the last ending at {geo['last']} above the gesture bar from {geo['nav']}", flush=True)
    path = page.js("location.pathname")
    back(target)
    deadline = time.time() + 5
    while time.time() < deadline and page.js(f"!!document.querySelector('{opened}')"):
        time.sleep(.2)
    still, now = page.js(f"!!document.querySelector('{opened}')"), page.js("location.pathname")
    assert not still and now == path, f"{where}: Android's back: the list {'still up' if still else 'down'}, " \
                                      f"the page {now!r} (was {path!r})"
    print(f"PASS: {where}: Android's back takes the list down, the page staying", flush=True)
    # again, and a word
    screen_tap(target, page, gear)
    until("the ⚙ panel", lambda: page.js("!!document.querySelector('.pg-panel:not([hidden]), .pg-sheet:not([hidden])')"), 10)
    time.sleep(.5)
    if page.js(f"!!document.querySelector('{index}')?.getClientRects().length"):
        screen_tap(target, page, index)
        time.sleep(.6)
    page.js(f"""(() => {{ const s = document.querySelector('[data-pg-group="{group}"]');
        [...s.querySelectorAll('button')].filter(b => b.getClientRects().length)[0].setAttribute('data-t-vocab', '1'); return true; }})()""")
    screen_tap(target, page, "[data-t-vocab]")
    until("the list again", lambda: page.js(f"document.querySelectorAll('.vocab-wrap .vr').length >= {words}"), 15)
    time.sleep(.6)
    page.js("document.querySelectorAll('.vocab-wrap .vr-go')[1].setAttribute('data-t-word', '1'); true")
    screen_tap(target, page, "[data-t-word]")
    until("the word's place lit", lambda: not page.js(f"!!document.querySelector('{opened}')")
          and page.js("document.querySelectorAll('.later-flash').length > 0"), 8)
    print(f"PASS: {where}: a word touched takes the list down and lights its place", flush=True)


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    tree = tmp / "translit"
    harness(checkout, "tests/words_translit_harness.py", "build", tree)
    page = fresh(target, stack, tree, ("corpus", "dict", "words"))
    bars(target, page)
    line(target, page)

    made = json.loads(harness(checkout, "tests/vocab_harness.py", "build", tmp / "vocab"))
    target.adb("shell", "am", "force-stop", APP)
    put_tree(target, tmp / "vocab/root", ("books", "youtube"))
    target.open()
    page = target.page(stack)
    until("the hub", lambda: page.js("!!window.ParsehPage"))
    vocab(target, page, made["multi_fa"], "levels", 4, "!!(window.ParsehVocabReader && ParsehVocabReader.panel)")
    vocab(target, page, f"/youtube/v/{made['fa_macro']}/", "watching", 5,
          "!!(window.ParsehPlayer && ParsehPlayer.vocab && ParsehPlayer.vocab.panel()"
          " && document.querySelectorAll('#segs .seg .w').length > 0)")
    for name in ("translit", "vocab"):
        shutil.rmtree(tmp / name, ignore_errors=True)
    print("PASS: a0.8.5's pages on the device", flush=True)
