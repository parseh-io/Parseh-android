# SPDX-License-Identifier: GPL-3.0-or-later
"""The study page's cards of Parseh a0.8.4 on the device, with real touches and Android's back.

Each part puts on the device the Persian-English pack one of Parseh's own tests makes for a device, and studies it:

  1. a picture card (tests/words_picture_harness.py's pack, eight words of place with their pictograms, the Persian
     dictionary and sentences): before the answer the asked word does not open ("… it opens after the answer.") and
     Android's back closes that cloud; after a wrong answer by touch the word opens its entry (داخل, inside) with the
     dictionary's help under it, and Android's back closes it;
  2. the Persian line (tests/words_ezafe_device.py's pack, made by the real builder): before the answer the line says
     no ezafe on the gap; the blank filled by touches, after it the line says only the ezafe the sentence writes
     (harf-e), not the parse's (ketāb man);
  3. a compound verb (tests/words_bridge_harness.py's pack, made by the real builder): both pieces of سفارش دادم are
     marked; a touch says one line for the compound; after the answer a touch opens سفارش دادن;
  4. the app's own translator, failing (a model folder that is not on the device), says its own reason through
     Parseh's seam (ParsehMT.failure, failNode), with no memory rule of Parseh's.

    tests/android/acceptance.py --serial emulator-5560 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only words-cards
"""
import json
import os
import shutil
import subprocess
import sys
import time

from acceptance import APP, until
from translator_device import later, screen_tap
from words_device import STORE, visible
from words_list_device import back, mark, put_tree

FA = "code=fa&gloss=en"
CLOUD = "[data-wd-cloud]"


def harness(checkout, *args):
    subprocess.run([sys.executable, "-B", *map(str, args)], cwd=checkout, check=True, capture_output=True,
                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


def fresh(target, stack, tree, folders=("corpus", "dict", "arasaac", "words")):
    """The device's Persian-English pair as `tree` holds it, nothing of the part before."""
    target.adb("shell", "am", "force-stop", APP)
    target.adb("shell", "run-as", APP, "rm", "-rf", STORE + "/words/fa-en", STORE + "/corpus/fa-en.words.db",
               STORE + "/corpus/fa-en.db", STORE + "/dict/fa.db")
    put_tree(target, tree, [f for f in folders if (tree / f).is_dir()])
    target.open()
    page = target.page(stack)
    until("the hub", lambda: page.js("!!window.ParsehPage"))
    return page


def met_elsewhere(checkout, tree, word, others):
    """a0.8.5 draws the next new word at random, a commoner one likelier: the pack's other words are met, due far
    ahead, so `word` is the one new word (as Parseh's tests/words_picture_open.mjs does since a0.8.5)."""
    sched = tree / "words/fa-en/schedule"
    sched.mkdir(parents=True, exist_ok=True)
    names = subprocess.run([sys.executable, "-B", "-c", "import json, sys; sys.path.insert(0, 'lib'); import wordstore;"
                            " print(json.dumps([wordstore.file_of(k) for k in sys.argv[1:]]))", *others],
                           cwd=checkout, check=True, capture_output=True, text=True,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")).stdout
    old = "2026-01-10T09:00:00+00:00"
    for key, name in zip(others, json.loads(names)):
        assert key != word
        (sched / name).write_text(json.dumps({
            "head": key, "trans": "", "level": 1, "rank": 40, "introduced": old,
            "state": {"state": "review", "due": "2099-01-01T09:00:00+00:00", "step": 0, "interval": 40, "ease": 2.5,
                      "reps": 6, "lapses": 0, "last_review": old},
            "history": [{"at": old, "rating": "good", "result": "right", "before": "review", "form": 2, "ref": "",
                         "trans": ""}]}, ensure_ascii=False), encoding="utf-8")


def settings(page, changes):
    page.api("/words/api/settings", {"code": "fa", "gloss": "en", "changes": changes})


def study(page):
    page.goto("/words/fa-en/study")
    return until("an exercise", lambda: page.js("window.ParsehWords?.study?.current()"), 30)


def cloud(page):
    return until("the cloud", lambda: page.js(f"""(() => {{ const c = document.querySelector('{CLOUD}');
        if (!c || !c.querySelector('[data-wd-entry], [data-wd-cloud-closed], [data-wd-cloud-none], [data-wd-cloud-noown], [data-wd-cloud-listed]')) return null;
        const e = c.querySelector('[data-wd-entry]'), r = c.getBoundingClientRect();
        return {{text: c.innerText.replace(/\\s+/g, ' ').trim(), head: e?.querySelector('.wd-cloud-word')?.innerText.trim(),
          means: [...(e?.querySelectorAll('.wd-cloud-means li') || [])].map(x => x.innerText.trim()),
          dict: !!c.querySelector('[data-wd-dict]'), left: r.left, right: r.right, width: innerWidth}}; }})()"""), 10)


def closed_by_back(target, page, what):
    path = page.js("location.pathname + location.search")
    back(target)
    until(what + ": the cloud closed by back", lambda: not page.js(f"!!document.querySelector('{CLOUD}')"), 5)
    assert page.js("location.pathname + location.search") == path, path


def tap_option(target, page, right):
    screen_tap(target, page, f'#study-stage .ex-option[data-correct="{1 if right else 0}"]')


def check(target, page):
    screen_tap(target, page, "#btn-check")
    return until("the verdict", lambda: page.js("document.querySelector('#study-result')?.innerText.trim()"), 10)


def picture(target, stack, tmp, checkout):
    tree = tmp / "picture"
    harness(checkout, "tests/words_picture_harness.py", "build", tree)
    met_elsewhere(checkout, tree, "داخل", ["بیرون", "بالا", "پایین", "کنار", "جلو", "پشت", "میان"])
    page = fresh(target, stack, tree, ("corpus", "dict", "arasaac", "words"))
    types = ['meaning', 'bank', 'typed', 'build', 'whole', 'word', 'word_meaning', 'picture_word', 'picture_choice',
             'picture_name', 'match', 'match_pictures']
    settings(page, {"types_off": [t for t in types if t != "picture_choice"], "direction": "production"})
    ex = study(page)
    assert ex["form"] == 8 and ex["word"]["head"] == "داخل", (ex["form"], ex.get("word"))
    asked = "#study-stage .ex-prompt [data-wd-asked]"
    assert not page.js(f"document.querySelector('{asked}').hasAttribute('data-wd-asked-open')")
    screen_tap(target, page, asked)
    before = cloud(page)
    assert before["text"] == "This is the word the exercise asks: it opens after the answer.", before
    closed_by_back(target, page, "before the answer")
    print("PASS: a picture card before the answer:", before["text"], "— Android's back closes it", flush=True)
    tap_option(target, page, right=False)
    verdict = check(target, page)
    assert not verdict.startswith("Right"), verdict
    screen_tap(target, page, asked)
    after = cloud(page)
    assert after["head"] == "داخل" and after["means"][:1] == ["inside"], after
    until("the dictionary's help under it", lambda: page.js(f"!!document.querySelector('{CLOUD} [data-wd-dict]')"), 15)
    assert 0 <= after["left"] and after["right"] <= after["width"] + .5, after
    text = cloud(page)["text"]
    closed_by_back(target, page, "after the answer")
    print(f"PASS: after a wrong answer by touch, داخل opens: {text[:300]} — Android's back closes it", flush=True)


def ezafe(target, stack, tmp, checkout):
    tree = tmp / "ezafe"
    harness(checkout, "tests/words_ezafe_device.py", "device", tree)
    page = fresh(target, stack, tree)
    settings(page, {"direction": "production"})
    ex = study(page)
    assert ex["form"] == 1 and ex["sentence_view"]["text"] == "کتاب من با حرفِ بزرگ شروع می‌شود.", ex.get("form")
    line = "document.querySelector('#study-stage .ex-said.ex-card-transliteration').textContent.trim()"
    before = page.js(line)
    # since a0.8.5 the parse's ezafe in the pack's table is said too, as a guess: ketāb-e man (Parseh's
    # tests/app_words_ezafe.mjs; the owner's yes of 2026-12-21); the written one stays harf-e
    assert before == "ketāb-e man bā ___ bozorg šoru' mi-šavad.", before
    assert page.js("!!document.querySelector('#study-stage .ex-card-transliteration [data-wd-guess]')"), "ketāb-e not a guess"
    screen_tap(target, page, "#study-stage .ex-blank")
    screen_tap(target, page, mark(page, "[...document.querySelectorAll('button')].find(b => b.getClientRects().length"
                                        " && !b.closest('.ex-bank') && b.textContent.trim() === 'حرف')"))
    verdict = check(target, page)
    until("the line whole", lambda: page.js(
        "document.querySelector('#study-stage .ex-card-transliteration').hasAttribute('data-wd-translit-after')"), 10)
    after = page.js(line)
    assert verdict.startswith("Right") and after == "ketāb-e man bā harf-e bozorg šoru' mi-šavad.", (verdict, after)
    print(f"PASS: the Persian line before: {before!r}; the blank filled by touches, after: {after!r}", flush=True)


def compound(target, stack, tmp, checkout):
    tree = tmp / "bridge"
    harness(checkout, "tests/words_bridge_harness.py", "device", tree)
    (tree / "corpus/fa-it.words.db").unlink()
    page = fresh(target, stack, tree)
    settings(page, {"direction": "comprehension"})
    target_sent = "من دیروز آن را برای او سفارش دادم."
    import sqlite3
    db = sqlite3.connect(tree / "corpus/fa-en.words.db")
    refs = {r: {"at": "2026-12-01T00:00:00+00:00", "src": s}
            for r, s in db.execute("SELECT ref, src FROM sent WHERE key = ?", ("دیروز",)) if s != target_sent}
    db.close()
    from words_after_device import put
    # lib/wordstore.py file_of: the key in UTF-8, every byte but ASCII letters and digits percent-encoded
    name = "".join(chr(b) if chr(b).isascii() and chr(b).isalnum() else "%%%02X" % b for b in "دیروز".encode())
    put(target, {"words/fa-en/blocked.json": json.dumps({"refs": refs}).encode()})
    old = "2026-01-10T09:00:00+00:00"
    for k in range(60):
        sched = {"head": "دیروز", "trans": "", "level": 1, "rank": 10, "introduced": old,
                 "state": {"state": "review", "due": "2026-01-11T09:00:00+00:00", "step": 0, "interval": 40,
                           "ease": 2.5, "reps": 6, "lapses": 0, "last_review": old},
                 "history": [{"at": old, "rating": "good", "result": "right", "before": "review", "form": 2,
                              "ref": "", "trans": ""}] * k}
        put(target, {f"words/fa-en/schedule/{name}.json": json.dumps(sched).encode()})
        got = page.api("/words/api/next", {"code": "fa", "gloss": "en", "filter": {}})
        if got.get("unit") == "دیروز" and got.get("form") == 5 and got.get("help"):
            break
    else:
        raise AssertionError("the meaning choice of دیروز with its help was never drawn")
    ex = study(page)
    assert ex["unit"] == "دیروز" and ex["sentence_view"]["text"] == target_sent, ex.get("unit")
    marked = page.js("[...document.querySelectorAll('#study-stage .wd-help')].map(h => h.textContent)")
    assert marked == ["سفارش", "دادم"], marked
    screen_tap(target, page, mark(page, "document.querySelectorAll('#study-stage .wd-help')[0]"))
    said = until("the help's line", lambda: page.js(
        "(e => e && e.getClientRects().length && e.textContent.trim())(document.querySelector('.wd-help-says'))"), 5)
    assert said == "سفارش دادم — to order", said
    tap_option(target, page, right=True)
    verdict = check(target, page)
    assert verdict.startswith("Right"), verdict
    screen_tap(target, page, mark(page, "document.querySelectorAll('#study-stage .wd-help')[1]"))
    try:
        opened = cloud(page)
    except AssertionError:
        # what the touch met: the piece, or something drawn over it
        print("the touch on دادم met:", page.js("""(() => { const e = document.querySelector('[data-t]'), r = e.getBoundingClientRect();
            const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return {piece: [Math.round(r.top), Math.round(r.bottom)], at: at ? at.outerHTML.slice(0, 160) : null,
                    expanded: e.getAttribute('aria-expanded'), clouds: document.querySelectorAll('[data-wd-cloud]').length,
                    cloud: (document.querySelector('[data-wd-cloud]') || {}).outerHTML?.slice(0, 600),
                    says: (document.querySelector('.wd-help-says') || {}).outerHTML?.slice(0, 300),
                    inner: innerHeight}; })()"""), flush=True)
        raise
    # since a0.8.5 a piece with no translation of its own says so and names its compound (data-wd-cloud-noown)
    print(f"دادم's cloud after the answer: {opened['text'][:200]!r}", flush=True)
    assert opened["head"] == "سفارش دادن" or "سفارش دادن" in opened["text"], opened
    pieces = page.js("[...document.querySelectorAll('#study-stage .wd-help')].map(h => h.getAttribute('aria-expanded'))")
    assert pieces == ["true", "true"], pieces
    closed_by_back(target, page, "the compound")
    print(f"PASS: both pieces marked {marked}; a touch says {said!r}; after the answer دادم opens {opened['head']}, "
          "both pieces marked", flush=True)


def translator_refusal(page):
    page.goto("/m/settings/reading/")
    until("Parseh's seam", lambda: page.js("!!window.ParsehMT && !!window.ParsehApp?.translator"), 30)
    spec = {"kind": "marian", "format": 1, "direction": "it-en", "encoder": "encoder_model.int8.onnx",
            "decoder": "decoder_model_merged.int8.onnx", "decoder_form": "merged", "source_spm": "source.spm",
            "target_spm": "target.spm", "vocab": "vocab.json", "vocab_size": 100, "pad_id": 99, "eos_id": 0,
            "unk_id": 1, "decoder_start_id": 99, "bar_ids": [99, 1], "target_token": "", "target_token_id": -1}
    ok, got = later(page, f"ParsehApp.translator.translate('mt/opusmt/opus-mt-not-here', {json.dumps(spec)}, "
                          "['Ciao.'])", 60)
    assert not ok and got["code"] in ("files", "runtime") and got["message"], got
    err = f"Object.assign(new Error({json.dumps(got['message'])}), {{code: {json.dumps(got['code'])}}})"
    ok, said = later(page, f"ParsehMT.failure({err}, 'it', 'en')", 30)
    assert ok and said["text"] == got["message"] and said["kind"] == "" and said["link"] == "Settings → Reading help" \
        and said["href"].startswith("/m/settings/reading/"), said
    drawn = until("failNode's words", lambda: page.js(
        f"(() => {{ const d = window.__fail || (window.__fail = ParsehMT.failNode({err}, 'it', 'en'));"
        f" return d.querySelector('.mtwhy').textContent; }})()") == got["message"] and page.js("window.__fail.outerHTML"), 10)
    assert "memory" not in drawn, drawn
    print(f"PASS: the app's translator refused ({got['code']}): {got['message']!r}; through Parseh's seam the same "
          f"words, kind {said['kind']!r}, no memory rule: {drawn}", flush=True)


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    assert not target.adb("shell", "run-as", APP, "ls", STORE + "/mt", check=False).strip(), \
        "the app holds a translation model"
    translator_refusal(page)
    picture(target, stack, tmp, checkout)
    ezafe(target, stack, tmp, checkout)
    compound(target, stack, tmp, checkout)
    for name in ("picture", "ezafe", "bridge"):
        shutil.rmtree(tmp / name, ignore_errors=True)
    print("PASS: a0.8.4's cards on the device", flush=True)
