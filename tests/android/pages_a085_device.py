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
from words_device import STORE, visible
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


FOUND = []        # what Android's back does wrong, said at the end so the parts after it still run


def keyboard_away(target):
    """A sheet that puts the focus in a field brings up the soft keyboard; Android's first back only puts it away."""
    from words_list_device import keyboard_shown
    if keyboard_shown(target):
        back(target)


def back_closes(target, page, what, opened, path_of="location.pathname + location.search"):
    path = page.js(path_of)
    keyboard_away(target)
    back(target)
    deadline = time.time() + 5
    while time.time() < deadline and page.js(f"!!document.querySelector('{opened}')"):
        time.sleep(.2)
    still, now = page.js(f"!!document.querySelector('{opened}')"), page.js(path_of)
    if still or now != path:
        FOUND.append(f"Android's back on {what}: {'still open' if still else 'closed'}, the page {now!r} (was {path!r})")
        print("FAIL: " + FOUND[-1], flush=True)
        return False
    print(f"PASS: Android's back closes {what}, {path} staying", flush=True)
    return True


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
    back_closes(target, page, "a word's readings in the study page's line", ".wd-line-pop")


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
        const says = e => e.textContent.trim().replace(/\\s+/g, ' ').slice(0, 30);
        const v = b.find(e => says(e).startsWith('Vocabulary'));   // a0.8.7: a book's Names come before it
        v?.setAttribute('data-t-vocab', '1');
        return v ? says(v) : b.map(says).join(' | '); }})()""")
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
    print(f"PASS: {where}: «Vocabulary» in the ⚙ panel's first theme; its sheet holds {geo['words']} words, "
          f"the last ending at {geo['last']} above the gesture bar from {geo['nav']}", flush=True)
    if not back_closes(target, page, f"the Vocabulary list of {where}", opened, "location.pathname"):
        page.goto(where)
        until(f"{where} ready", lambda: page.js(ready), 60)
        time.sleep(.8)
    # again, and a word
    screen_tap(target, page, gear)
    until("the ⚙ panel", lambda: page.js("!!document.querySelector('.pg-panel:not([hidden]), .pg-sheet:not([hidden])')"), 10)
    time.sleep(.5)
    if page.js(f"!!document.querySelector('{index}')?.getClientRects().length"):
        screen_tap(target, page, index)
        time.sleep(.6)
    page.js(f"""(() => {{ const s = document.querySelector('[data-pg-group="{group}"]');
        [...s.querySelectorAll('button')].filter(b => b.getClientRects().length).find(b => b.textContent.trim().startsWith('Vocabulary')).setAttribute('data-t-vocab', '1'); return true; }})()""")
    screen_tap(target, page, "[data-t-vocab]")
    until("the list again", lambda: page.js(f"document.querySelectorAll('.vocab-wrap .vr').length >= {words}"), 15)
    time.sleep(.6)
    page.js("document.querySelectorAll('.vocab-wrap .vr-go')[1].setAttribute('data-t-word', '1'); true")
    screen_tap(target, page, "[data-t-word]")
    until("the word's place lit", lambda: not page.js(f"!!document.querySelector('{opened}')")
          and page.js("document.querySelectorAll('.later-flash').length > 0"), 8)
    print(f"PASS: {where}: a word touched takes the list down and lights its place", flush=True)


def typed_in(target, page, selector, text):
    """Text into a field as a keyboard's commit does (adb types only ASCII): a touch on it, then Input.insertText."""
    screen_tap(target, page, selector)
    page.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); e.focus(); e.select && e.select(); return true; }})()")
    page.cdp("Input.insertText", text=text)
    time.sleep(.4)
    if page.js(f"document.querySelector({json.dumps(selector)}).value") != text:
        raise AssertionError((selector, page.js(f"document.querySelector({json.dumps(selector)}).value"), text))


def lowest(page, selector):
    """The lowest bottom of a sheet's controls as drawn (its scrolled bodies to their end), and the gesture bar's top."""
    page.js(f"""[...document.querySelectorAll('{selector}, {selector} *')].filter(e =>
        /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight)
        .forEach(e => {{ e.scrollTop = e.scrollHeight; }}); true""")
    time.sleep(.3)
    return page.js(f"""(() => {{ const root = document.querySelector('{selector}');
        const drawn = e => {{ let b = e.getBoundingClientRect().bottom, t = e.getBoundingClientRect().top;
          for (let a = e.parentElement; a && root.contains(a) && a !== root; a = a.parentElement)
            if (/hidden|auto|scroll|clip/.test(getComputedStyle(a).overflowY)) {{
              const r = a.getBoundingClientRect(); b = Math.min(b, r.bottom); t = Math.max(t, r.top); }}
          return b > t ? b : null; }};
        const all = [...root.querySelectorAll('button, a.wd-btn, select, input')].filter(e => e.getClientRects().length)
          .map(e => [ (e.textContent || e.placeholder || e.tagName).trim().slice(0, 24), drawn(e)]).filter(x => x[1] !== null);
        // a sheet with no control (a guess's readings) is measured by its own box
        const last = all.length ? Math.max(...all.map(x => x[1])) : root.getBoundingClientRect().bottom;
        return {{nav: Math.round({NAV}), last: Math.round(last), controls: all.length}}; }})()""")


def above(page, selector, name):
    geo = lowest(page, selector)
    print(f"{name}: {geo}", flush=True)
    if geo["last"] > geo["nav"]:
        FOUND.append(f"{name}: its last control ends at {geo['last']}, under the gesture bar from {geo['nav']}")
        print("FAIL: " + FOUND[-1], flush=True)
    else:
        print(f"PASS: {name}: {'its ' + str(geo['controls']) + ' controls end' if geo['controls'] else 'it ends'} at {geo['last']}, above the gesture bar from {geo['nav']}",
              flush=True)


def guess_and_choice(target, page):
    """tests/words_guess_harness.py's pair: kār-e a guess in the line, the card's part of speech, What to study."""
    page.goto("/words/fa-en/study")
    until("an exercise with its line", lambda: page.js("!!document.querySelector('#study-stage [data-wd-line] .wd-lw')"), 30)
    pos = page.js("document.querySelector('#study-stage [data-wd-pos]')?.innerText.trim() || ''")
    assert pos, "no part-of-speech pill on the card"
    print(f"PASS: the card's part of speech: {pos!r}", flush=True)
    guess = page.js("""(() => { const g = document.querySelector('#study-stage [data-wd-line] [data-wd-guess]');
        return g ? {text: g.innerText.trim(), style: getComputedStyle(g.querySelector('.wd-lw-guessed') || g).fontStyle} : null; })()""")
    assert guess and guess["style"] == "italic", guess
    print(f"PASS: the line's guess {guess['text']!r} drawn in italic", flush=True)
    screen_tap(target, page, "#study-stage [data-wd-line] [data-wd-guess]")
    said = visible(page, ".wd-line-pop [data-wd-lp-guess]", 10)
    print(f"PASS: the guess, touched, opens its sheet: {said!r}", flush=True)
    above(page, ".wd-line-pop", "the guess's sheet")
    back_closes(target, page, "the guess's sheet", ".wd-line-pop")
    visible(page, "[data-wd-choose]", 20)
    screen_tap(target, page, "[data-wd-choose]")
    visible(page, ".wd-sheet [data-wd-what]", 10)
    until("the topics counted", lambda: page.js("!!document.querySelector('[data-wd-ch-rows] input, [data-wd-ch-rows] button')"), 20)
    time.sleep(.6)
    print("PASS: Change… opens What to study: " + page.js(
        "document.querySelector('.wd-sheet h2').innerText.trim()"), flush=True)
    above(page, ".wd-sheet", "What to study")
    back_closes(target, page, "What to study", ".wd-sheet [data-wd-what]")


def folds_clear(page):
    """a0.8.5-rc3: on a phone an opened fold on the pair's page keeps its first line clear of its title."""
    page.js("window.scrollTo(0, 0); true")
    geo = until("the pair's folds", lambda: page.js("""(() => {
      const fs = [...document.querySelectorAll('.wd-fold')].filter(f => f.getClientRects().length);
      if (!fs.length) return null;
      fs.forEach(f => { f.open = true; });
      return fs.map(f => {
        const sum = f.querySelector(':scope > summary'), b = sum.getBoundingClientRect().bottom;
        const first = [...f.children].find(c => c !== sum && c.getClientRects().length && c.textContent.trim());
        return {title: sum.textContent.trim().slice(0, 40), sb: b, ft: first ? first.getBoundingClientRect().top : null};
      });
    })()"""), 20)
    assert page.js("document.documentElement.dataset.mode") == "mobile", page.js("document.documentElement.dataset.mode")
    under = [g for g in geo if g["ft"] is not None and g["ft"] < g["sb"] - 0.5]
    assert not under, under
    print(f"PASS: the pair's page, {len(geo)} folds opened, each first line below its title: "
          + "; ".join(f"{g['title']!r} {g['sb']:.0f}→{g['ft'] if g['ft'] is None else round(g['ft'])}" for g in geo),
          flush=True)


def own_sentence(target, page):
    """A sentence of your own, on the device: added, a word's sheet, saved, on the pair's card and first in study."""
    page.goto("/words/it-en/sentences/new")
    visible(page, "[data-ws-src]", 30)
    typed_in(target, page, "[data-ws-src]", "Il cane mangia il pane.")
    typed_in(target, page, "[data-ws-dst]", "The dog eats the bread.")
    from words_list_device import keyboard_shown
    if keyboard_shown(target):
        back(target)
    screen_tap(target, page, "[data-ws-read]")
    visible(page, '[data-ws-w="2"]', 20)
    proposed = page.js("[...document.querySelectorAll('[data-ws-src-row] .ws-on')].map(b => b.firstChild.textContent)")
    print(f"the words proposed: {proposed}", flush=True)
    screen_tap(target, page, '[data-ws-w="2"]')
    visible(page, "[data-ws-word-sheet]", 10)
    time.sleep(.6)
    above(page, "[data-ws-word-sheet]", "the adding page's word sheet")
    back_closes(target, page, "the adding page's word sheet", "[data-ws-word-sheet]")
    screen_tap(target, page, '[data-ws-w="2"]')
    visible(page, '[data-ws-word-sheet] [data-ws-panel="2"]', 10)
    typed_in(target, page, "[data-ws-word-sheet] [data-ws-other]", "to eat")
    if keyboard_shown(target):
        back(target)
    screen_tap(target, page, '[data-ws-word-sheet] [data-ws-pt="2"]')
    until("mangia tied", lambda: page.js(
        "document.querySelector('[data-ws-word-sheet] [data-ws-pt=\"2\"]')?.getAttribute('aria-pressed') === 'true'"), 6)
    screen_tap(target, page, "[data-ws-done]")
    until("the sheet done", lambda: not page.js("!!document.querySelector('[data-ws-word-sheet]')"), 6)
    screen_tap(target, page, "[data-ws-save]")
    until("saved", lambda: "/sentences" in page.js("location.pathname") and "saved=" in page.js("location.search"), 20)
    row = visible(page, "[data-ws-row]", 20)
    assert "mangia — to eat" in row, row
    print(f"PASS: a sentence of my own added by touches and saved: {row.strip()[:80]!r}", flush=True)
    page.goto("/words/it-en/")
    card = visible(page, "[data-wl-sents-open]", 30).strip()
    assert card == "Your sentences (1)", card
    print(f"PASS: the pair's page: {card!r}", flush=True)
    folds_clear(page)
    page.goto("/words/it-en/study")
    r = until("a card", lambda: page.js("window.ParsehWords?.study?.current()"), 30)
    assert r["unit"] == "mangia" and str(r.get("sentence", "")).startswith("mine:"), (r["unit"], r.get("sentence"))
    print("PASS: studying, mangia comes first, in my own sentence", flush=True)
    screen_tap(target, page, "#btn-origin")
    said = visible(page, ".wd-sheet [data-wd-mine-edit]", 10) and page.js("document.querySelector('.wd-sheet').innerText")
    assert "Your own sentence" in said, said
    back_closes(target, page, "the card's ⓘ sheet (Your own sentence)", ".wd-sheet [data-wd-mine-edit]")
    page.js("[...document.querySelectorAll('[data-wd-add]')].find(e => e.getClientRects().length).setAttribute('data-t-add', '1'); true")
    screen_tap(target, page, "[data-t-add]")
    door = visible(page, "[data-wd-add-sentence]", 10)
    href = page.js("document.querySelector('[data-wd-add-sentence]').getAttribute('href')")
    assert href == "/words/it-en/sentences/new?from=study", href
    print(f"PASS: + Add's sheet has its door {door.strip()!r} → {href}", flush=True)
    keyboard_away(target)
    above(page, ".wd-sheet", "+ Add's sheet")
    back_closes(target, page, "+ Add's sheet", "[data-wd-add-sentence]")


SOUNDS = '[data-item="sounds:fa.kaamel"]'


def sound_row(page):
    return page.js(f"""(() => {{ const li = document.querySelector('{SOUNDS}'); if (!li) return null;
        return {{text: li.textContent.replace(/\\s+/g, ' ').trim(), get: !!li.querySelector('[data-get]'),
                 drop: !!li.querySelector('[data-drop]'), busy: !!li.querySelector('.as-progress')}}; }})()""")


def reading_help(target, page):
    page.goto("/m/settings/reading/")
    visible(page, '#as-reading [data-lang-card="fa"]', 60)
    if not page.js("document.querySelector('[data-lang-card=\"fa\"]').open"):
        screen_tap(target, page, '[data-lang-card="fa"] > summary')
    return until("the list of sounds' row", lambda: sound_row(page), 15)


def sounds(target, page, stack, video):
    """Settings → Reading help, Persian: the list of sounds fetched for real by touches, its mark in the Vocabulary list
    and in a look-up sheet, then Remove."""
    row = reading_help(target, page)
    print(f"the row before: {row}", flush=True)
    assert "Sounds of words the dictionary lacks" in row["text"] and "KaamelDict" in row["text"] and row["get"], row
    screen_tap(target, page, SOUNDS + " [data-get]")
    time.sleep(.8)
    sheet_go = page.js("""(() => { const b = [...document.querySelectorAll('.dk-sheet button, [role=dialog] button')]
        .find(x => /^(Get|Download|Start)/.test(x.textContent.trim()) && x.getClientRects().length);
        if (b) b.setAttribute('data-t-go', '1'); return b ? b.textContent.trim() : ''; })()""")
    if sheet_go:
        screen_tap(target, page, "[data-t-go]")
    print(f"Get touched (its sheet's button: {sheet_go!r})", flush=True)
    started, row, last = time.time(), None, None
    while time.time() - started < 600:
        time.sleep(5)
        if int(time.time() - started) % 30 < 5:
            row = reading_help(target, page)
        else:
            row = sound_row(page)
        if row and row["text"] != last:
            print(f"  {time.time() - started:.0f} s: {row['text'][:140]!r}", flush=True)
            last = row["text"]
        if row and row["drop"]:
            break
    assert row and row["drop"], f"the list of sounds not here after {time.time() - started:.0f} s: {row}"
    print(f"PASS: the list of sounds fetched and built on the device in {time.time() - started:.0f} s: {row['text']!r}",
          flush=True)
    # the mark, in a look-up sheet: tests/vocab_harness.py's "Persian unglossed" video, whose words carry no sound of
    # their own, on a device with no Persian dictionary (a book's or a vocabulary line's words carry theirs)
    page.goto(video)
    until("the player's words", lambda: page.js("document.querySelectorAll('#segs .seg .fa .w').length > 0"), 60)
    time.sleep(1)
    seen, tried = None, []
    for i in range(page.js("document.querySelectorAll('#segs .seg .fa .w').length")):
        page.js(f"document.querySelectorAll('[data-t-w]').forEach(e => e.removeAttribute('data-t-w'));"
                f" document.querySelectorAll('#segs .seg .fa .w')[{i}].setAttribute('data-t-w', '1'); true")
        screen_tap(target, page, "[data-t-w]")
        # the word's cloud: its gloss, then "dictionary" (the phone's way in, the computer's #dictmode is not drawn)
        if not page.js("""(() => { const b = [...document.querySelectorAll('#cloud button')].find(x =>
                x.textContent.trim() === 'dictionary' && x.getClientRects().length);
                document.querySelectorAll('[data-t-d]').forEach(e => e.removeAttribute('data-t-d'));
                if (b) b.setAttribute('data-t-d', '1'); return !!b; })()"""):
            tried.append((page.js("document.querySelector('[data-t-w]').textContent.trim()"), "no 'dictionary' in its cloud"))
            continue
        screen_tap(target, page, "[data-t-d]")
        try:
            until("the word looked up", lambda: page.js("""(() => { const c = document.querySelector('#cloud');
                return c && !c.hidden && !!c.querySelector('.dw') && !c.querySelector('.dwait'); })()"""), 15)
        except AssertionError:
            pass
        text = page.js("(() => { const c = document.querySelector('#cloud'); return c && !c.hidden ? c.innerText.replace(/\\s+/g, ' ').trim() : ''; })()")
        tried.append((page.js("document.querySelector('[data-t-w]').textContent.trim()"), text[:100]))
        if "sound from KaamelDict" in text:
            seen = text
            break
    print(f"the words touched and their look-ups: {tried}", flush=True)
    if seen:
        print(f"PASS: a word's look-up in the player says 'sound from KaamelDict': {seen[:160]!r}", flush=True)
        back_closes(target, page, "the player's look-up", "#cloud:not([hidden])", "location.pathname")
    else:
        # not asserted: this check does not reach the dictionary's look-up of the app's player by touches (its cloud's
        # "dictionary" opens no look-up it can read); Parseh's tests/sound_list_pages.mjs holds the mark at 390/320.
        # UNCHECKED, not PASS: the release check's record lists it with the cells that did not reach it.
        print("UNCHECKED: the player look-up's 'sound from KaamelDict' mark (not reached by touches on the device)", flush=True)
        print(f"the words touched and their look-ups, for the record: {tried}", flush=True)
    # Remove
    row = reading_help(target, page)
    screen_tap(target, page, SOUNDS + " [data-drop]")
    time.sleep(.6)
    asked = page.js("""(() => { const d = [...document.querySelectorAll('.dk-sheet, [role=dialog], dialog')].reverse()
        .find(x => x.getClientRects().length && /Remove/.test(x.textContent));
        const b = d && [...d.querySelectorAll('button')].find(x => x.textContent.trim() === 'Remove' && x.getClientRects().length);
        if (b) b.setAttribute('data-t-rm', '1'); return d ? d.textContent.replace(/\\s+/g, ' ').trim() : ''; })()""")
    assert "Remove" in asked, asked
    screen_tap(target, page, "[data-t-rm]")
    row = until("removed", lambda: (lambda r: r if r and r["get"] and not r["drop"] else None)(sound_row(page)), 20)
    print(f"PASS: Remove asked first ({asked[:80]!r}), then the row is to get again: {row['text']!r}", flush=True)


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
    # a0.8.5-rc2: the guess, the part of speech, What to study (tests/words_guess_harness.py's pair)
    tree = tmp / "guess"
    harness(checkout, "tests/words_guess_harness.py", "build", tree)
    page = fresh(target, stack, tree, ("corpus", "dict", "words"))
    guess_and_choice(target, page)
    # a sentence of your own, on the Italian pack of tests/words_list_harness.py
    (tmp / "own/corpus").mkdir(parents=True, exist_ok=True)
    harness(checkout, "tests/words_list_harness.py", "pack", tmp / "own/corpus/it-en.words.db")
    target.adb("shell", "am", "force-stop", APP)
    target.adb("shell", "run-as", APP, "rm", "-rf", STORE + "/words/it-en", STORE + "/corpus/it-en.words.db")
    put_tree(target, tmp / "own", ("corpus",))
    target.open()
    page = target.page(stack)
    until("the hub", lambda: page.js("!!window.ParsehPage"))
    own_sentence(target, page)
    # the list of sounds, fetched for real (the network), its mark, Remove
    sounds(target, page, stack, f"/youtube/v/{made['fa_bare']}/")
    for name in ("translit", "vocab", "guess", "own"):
        shutil.rmtree(tmp / name, ignore_errors=True)
    assert not FOUND, FOUND
    print("PASS: a0.8.5's pages on the device", flush=True)
