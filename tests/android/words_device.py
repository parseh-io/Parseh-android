# SPDX-License-Identifier: GPL-3.0-or-later
"""Words in the Android WebView with a real translator and a paired, disposable computer."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time

from acceptance import APP, pair_partner, start_partner, until


PAIR = "/words/it-en/"
QUERY = "?code=it&gloss=en"
STORE = "no_backup/parseh"


def only_new(target, word="forno", others=("riva",)):
    """a0.8.5 draws the next new word at random: the pack's other new words are met, due far ahead, so `word` is the
    one drawn (as Parseh's own suites do since a0.8.5)."""
    import io
    old = "2026-01-10T09:00:00+00:00"
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for key in others:
            assert key != word and key.isascii()
            body = json.dumps({"head": key, "trans": "", "level": 1, "rank": 40, "introduced": old,
                               "state": {"state": "review", "due": "2099-01-01T09:00:00+00:00", "step": 0,
                                         "interval": 40, "ease": 2.5, "reps": 6, "lapses": 0, "last_review": old},
                               "history": [{"at": old, "rating": "good", "result": "right", "before": "review",
                                            "form": 2, "ref": "", "trans": ""}]}).encode()
            info = tarfile.TarInfo(f"words/it-en/schedule/{key}.json")
            info.size, info.mtime = len(body), int(time.time())
            tar.addfile(info, io.BytesIO(body))
    subprocess.run(["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-xf", "-", "-C", STORE],
                   input=data.getvalue(), check=True, timeout=60)


def one_bar(page, title=None):
    """Check the visible bar, including late-drawn bars in the editor and the add flows."""
    until("app bar on " + page.js("location.pathname"), lambda: page.js("!!document.querySelector('.dk-bar')"))
    if title:
        visible(page, ".dk-bar-gear")
    state = page.js("""(() => {
      const visible = e => e?.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
      const bars = [...document.querySelectorAll('.dk-bar')].filter(visible);
      const extra = [...document.querySelectorAll('body > .parseh-bar, body > header.m-topbar, body > header.topbar, '
        + '[data-parseh-theme], .m-home, a.hublink, .dk-back, .m-back')].filter(e => visible(e) && !e.closest('.dk-bar'));
      const t = bars[0]?.querySelector('.dk-bar-title');
      return {path: location.pathname, count: bars.length, extra: extra.map(e => e.outerHTML.slice(0,120)),
        title: visible(t) ? t.textContent.trim() : '', gear: !!visible(bars[0]?.querySelector('.dk-bar-gear'))};
    })()""")
    assert state["count"] == 1 and not state["extra"], state
    if title:
        assert state["title"] == title and state["gear"], state


def visible(page, selector, timeout=40):
    return until(selector, lambda: page.js(f"""(() => {{
        const e = document.querySelector({json.dumps(selector)});
        return e?.getClientRects().length && !e.closest('[data-last-known], [inert]') && (e.innerText || true);
    }})()"""), timeout)


def click(page, selector):
    visible(page, selector)
    page.js(f"document.querySelector({json.dumps(selector)}).click()")


def pack(checkout, tree, bands):
    # Use Parseh's fixture schema and thin-pair counts. Both revisions include the untranslated oven sentences.
    subprocess.run([sys.executable, "-B", "-c", """
import sys, json, os
sys.path.insert(0, sys.argv[1])
import app_device, words_fixture as fixture
path = sys.argv[2]
os.makedirs(os.path.dirname(path), exist_ok=True)
c = fixture.italian(path + '.new', extra=fixture.solo_words())
c.execute("INSERT OR REPLACE INTO meta VALUES ('bands', ?)", (json.dumps(app_device.BANDS[sys.argv[3]]),))
c.commit()
c.close()
os.replace(path + '.new', path)
""", str(checkout / "tests"), str(tree / "corpus/it-en.words.db"), bands], check=True)


def install_model(target, tmp, model):
    """Optional offline fixture from 'python3 lib/getmt.py it en' in a disposable Parseh tree."""
    archive = tmp / "model.tar"
    with tarfile.open(archive, "w") as tar:
        for name in ("engine", "it-en", "pairs.json"):
            tar.add(model / name, arcname="mt/" + name)
    with archive.open("rb") as stream:
        subprocess.run(["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-xf", "-", "-C", STORE],
                       stdin=stream, check=True, timeout=60)
    target.adb("shell", "run-as", APP, "test", "-s", STORE + "/mt/it-en/meta.json")


def no_pack(page):
    visible(page, '[data-pack-state="missing"]')
    assert not page.js("""!!document.querySelector('.wd-card:not(.wd-chooser):not([data-status]), '
        + '[data-wd-build], [data-get-corpus], [data-study], [data-levels], [data-wd-placement], .wd-settings')""")
    one_bar(page, "Words · Italian")


def hover(page, selector, tap=False):
    # The phone keeps :hover after a tap. Exercise the real Chromium rule, without changing the stylesheet.
    x, y = page.js(f"""(() => {{
        const b = document.querySelector({json.dumps(selector)});
        b.scrollIntoView({{block:'center', behavior:'instant'}});
        const r = b.getBoundingClientRect();
        return [r.x+r.width/2, r.y+r.height/2];
    }})()""")
    page.cdp("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    visible(page, selector + ":hover", 5)
    time.sleep(.25)  # The colour transition lasts .12 s.
    ratio = contrast(page, selector)
    if tap:
        page.cdp("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": x, "y": y}])
        try:
            time.sleep(.15)
            contrast(page, selector)
        finally:
            page.cdp("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
    return ratio


def contrast(page, selector):
    visible(page, selector)
    ratio = page.js(f"""(() => {{
        const el = document.querySelector({json.dumps(selector)});
        let paper;
        for (let n = el; n; n = n.parentElement) {{
            paper = getComputedStyle(n).backgroundColor;
            if (paper.startsWith('rgb(')) break;
        }}
        function lum(rgb) {{
            const channels = rgb.match(/[0-9.]+/g).slice(0,3).map(c => c/255)
                .map(v => v <= .04045 ? v/12.92 : ((v+.055)/1.055)**2.4);
            return channels[0]*.2126 + channels[1]*.7152 + channels[2]*.0722;
        }}
        const a = lum(getComputedStyle(el).color), b = lum(paper);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }})()""")
    assert ratio >= 4.5, (selector, ratio)
    return round(ratio, 2)


def study(page):
    page.api("/words/api/settings", {"code": "it", "gloss": "en", "changes": {"direction": "production"}})
    page.goto(PAIR + "word/forno")
    one_bar(page, "forno")          # a0.8.5: a word's page is named by its word, studying by "Study"
    page.goto(PAIR + "study?topic=noun.artifact", PAIR + "study")
    one_bar(page, "Study")
    assert visible(page, "[data-wd-machine-go]") == "Show a machine’s reading"
    ex = page.js("ParsehWords.study.current()")
    assert ex["unit"] == "forno" and ex["form"] == 1 and ex["machine"]["when"] == "now", ex
    click(page, "[data-wd-machine-go]")
    line = visible(page, "[data-wd-machine-line] bdi", 90)
    assert len(line) > 3 and line != ex["machine"]["text"], line
    click(page, "#btn-origin")
    assert "kept nowhere" in visible(page, "[data-wd-machine-credit]")
    assert "CC BY 2.0 FR" in visible(page, ".wd-sheet-body")
    toggle = "[data-wd-form1]"
    assert visible(page, toggle) == "Let me choose this word, not type it"
    click(page, toggle)
    until("bank toggle saved", lambda: page.js(
        "document.querySelector('[data-wd-form1]').textContent === 'Ask me to type this word again'"))
    assert visible(page, "[data-keep]") == "Copy into a deck…"
    click(page, "[data-keep]")
    visible(page, "[data-keep-go]")
    assert page.js("document.querySelector('[data-deck] option').textContent") == "A new deck: Words · Italian"
    click(page, "[data-keep-go]")
    until("copy saved", lambda: page.api("/words/api/decks" + QUERY)["decks"])
    until("copy dialog closed", lambda: page.js("!document.querySelector('.wd-sheet')"))
    click(page, "#study-stage .ex-blank")
    visible(page, ".ex-cloud-pick")
    page.js("[...document.querySelectorAll('.ex-cloud-pick')].find(e => e.textContent.trim() === "
            "ParsehWords.study.current().answer).click()")
    visible(page, "#btn-check")
    ratios = {}
    for theme in ("light", "sepia", "dark"):
        click(page, ".dk-bar-gear")
        click(page, "[data-pg-index=colours]")
        visible(page, "[data-pg-row=theme] .pg-chip")
        page.js("[...document.querySelectorAll('[data-pg-row=theme] .pg-chip')].find(e => "
                f"e.textContent.toLowerCase() === '{theme}').click()")
        page.js("ParsehGear.mounted().close()")
        until(theme, lambda: page.js(f"(document.body.dataset.theme || 'light') === '{theme}'"))
        ratios[theme] = [contrast(page, ".dk-bar-title"), contrast(page, "[data-wd-machine-line] bdi"),
                         hover(page, "#btn-check", tap=theme == "dark")]
    visible(page, "#btn-next")
    ratios["dark Next"] = hover(page, "#btn-next")
    print("PASS: Words, bank toggle, origin, copy, real translation and primary button contrast", ratios, flush=True)
    page.goto(PAIR + "study?topic=noun.artifact", PAIR + "study")
    assert not page.js("!!document.querySelector('[data-wd-machine-line]')")
    return line, ex["sentence"]


def storage(target, tree, line, sentence):
    """Check the actual schedule and deck on both sides, including each sync journal."""
    history = "words/it-en/schedule/forno.json"
    until("answer and deck on the computer", lambda:
          (tree / history).exists() and sentence in (tree / history).read_text()
          and any("forno" in f.read_text() for f in tree.glob("exercises/*/*/items/*.json")), 120)
    roots = ["words", "exercises", "config/sync", "corpus/it-en.words.db"]
    local = subprocess.check_output(["adb", "-s", target.serial, "exec-out", "run-as", APP,
                                     "tar", "-cf", "-", "-C", STORE, *roots], timeout=60)
    assert sentence.encode() in local and b"wordprog:it-en/forno" in local and b"/items/" in local
    assert line.encode() not in local, "reading saved on device"
    for folder in roots:
        root = tree / folder
        for f in [root] if root.is_file() else root.rglob("*"):
            if f.is_file():
                assert line.encode() not in f.read_bytes(), f
    print("PASS: schedule and deck synced, reading absent from both stores and sync logs", flush=True)


def device_file(target, path):
    """A file of the app's private store, or None when it is not there. `adb exec-out` does not pass on the
    device's exit status (a missing file gives cat's complaint on stdout), so `adb shell test` asks first."""
    there = subprocess.run(["adb", "-s", target.serial, "shell", "run-as", APP, "test", "-f", STORE + "/" + path],
                           capture_output=True, timeout=60)
    if there.returncode == 1:
        return None
    assert there.returncode == 0, there
    return subprocess.check_output(["adb", "-s", target.serial, "exec-out", "run-as", APP, "cat", STORE + "/" + path],
                                   timeout=60)


def delete_pack(target, page, peer, partner, state):
    """Parseh a0.8.2: Delete the practice pack… on a device. Only the pack goes: the word's progress stays, the
    page offers Get it from <computer> again, no sync brings it back by itself, and getting it again goes on."""
    history, pack_db = "words/it-en/schedule/forno.json", "corpus/it-en.words.db"
    progress = device_file(target, history)
    assert progress and device_file(target, pack_db), "no progress or pack on the device before deleting"
    page.goto(PAIR)
    visible(page, '[data-pack-state="current"]')
    assert visible(page, "[data-wd-pack-delete]") == "Delete the practice pack…"
    click(page, "[data-wd-pack-delete]")
    said = visible(page, ".wd-sheet")
    assert said.startswith("Delete the practice pack?") and "What you learned stays" in said, said
    assert page.js("[...document.querySelectorAll('.wd-sheet-acts button')].map(b => b.innerText)") == [
        "Keep it", "Delete it"]
    click(page, "[data-wd-pack-delete-go]")
    toast = until("the deletion's toast", lambda: re.fullmatch(
        r"The practice pack is deleted: .+ freed\.",
        page.js("document.querySelector('.wd-toast')?.textContent?.trim() || ''")))
    no_pack(page)
    assert "Get it from " + partner in visible(page, "[data-wd-get]:enabled")
    assert device_file(target, pack_db) is None, "the pack file stayed"
    assert device_file(target, history) == progress, "the word's progress changed"

    def synced_since(before):
        status = page.api("/settings/api/devices/overview", {})["status"]["partners"].get(peer, {})
        return (status.get("state") == "idle" and status.get("last_ok") and status["last_ok"] != before
                and not status.get("last_error"))
    before = page.api("/settings/api/devices/overview", {})["status"]["partners"].get(peer, {}).get("last_ok")
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("a sync after the deletion", lambda: synced_since(before), 120)
    page.goto(PAIR)
    no_pack(page)
    assert device_file(target, pack_db) is None, "a sync brought the deleted pack back"
    assert state()["offers"], "the computer's pack is no longer offered"
    click(page, "[data-wd-get]")
    visible(page, '[data-pack-state="current"]', 90)
    assert device_file(target, history) == progress, "getting the pack again changed the word's progress"
    print("PASS: deleted the practice pack in a sheet (" + toast.group() + "), progress kept, Get it from "
          + partner + " offered, not brought back by a sync, and got again", flush=True)


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    if os.environ.get("PARSEH_TEST_MT"):
        install_model(target, tmp, Path(os.environ["PARSEH_TEST_MT"]))
    page.goto("/words/?all", "/words/")
    visible(page, "a.wd-lang")
    one_bar(page, "Words")
    page.goto(PAIR)
    no_pack(page)
    assert visible(page, 'a[data-wd-pair][href="/m/settings/devices/"]') == "Pair a computer"
    refusal = page.api("/words/api/build", {"code": "it", "gloss": "en"}, expected=(409,))
    assert "made on a computer" in refusal["error"], refusal
    port, computer = start_partner(stack, apk, tmp, lambda tree: pack(checkout, tree, "under"))
    tree, = tmp.glob("parseh-*/VERSION")
    tree = tree.parent
    peer = pair_partner(target, page, stack, port, computer)
    def sync():
        page.api("/settings/api/devices/sync-now", {"partner": peer})
    def state():
        return page.api("/words/api/state" + QUERY)
    sync()
    offer = until("computer's pack offer", lambda: state()["offers"], 120)[0]
    route = "tcp:" + str(port)
    target.adb("reverse", "--remove", route)
    try:
        target.adb("shell", "am", "force-stop", APP)
        target.open()
        page = target.page(stack)
        page.goto(PAIR)
        no_pack(page)
        assert visible(page, "[data-wd-away]").startswith(offer["name"] + " does not answer just now")
        assert page.js("document.querySelector('[data-wd-get]').disabled")
    finally:
        target.adb("reverse", "--no-rebind", route, route)
    target.adb("shell", "am", "force-stop", APP)
    target.open()
    page = target.page(stack)
    page.goto(PAIR)
    no_pack(page)
    assert "Get it from " + offer["name"] in visible(page, "[data-wd-get]:enabled")
    click(page, "[data-wd-get]")
    visible(page, '[data-pack-state="current"]', 90)
    assert "18 of the 20 words" in visible(page, "[data-few-sentences]")
    assert not page.js("!!document.querySelector('[data-wd-build]')")
    print("PASS: no device build, unpaired, offline and reachable launches, fetched thin pack", flush=True)

    page.goto("/m/settings/devices/")
    visible(page, "#as-devices [data-partner]")
    pack(checkout, tree, "over")
    sync()
    until("sync replaced the thin pack", lambda: not state()["pack"]["few_sentences"], 120)
    card = until("one received for the pack", lambda: re.search(
        r"\b1 received\b", page.js("document.querySelector('#as-devices [data-partner]')?.innerText || ''")))
    # The live progress card updates separately from the settlement history loaded when opening Devices.
    page.goto("/m/settings/devices/")
    assert "practice pack came from" in visible(page, '[data-settled-what="pack"]')
    print("PASS: newer practice pack settled and counted as", card.group(), flush=True)
    page.goto(PAIR)
    visible(page, "[data-study]")
    assert not page.js("!!document.querySelector('[data-few-sentences]')")
    if not state()["machine"]["have"]:
        if not page.js("document.querySelector('[data-wd-machine-card]').open"):
            click(page, "[data-wd-machine-card] summary")
        click(page, "[data-wd-mach-get]")
        click(page, "[data-wd-mach-go]")
        until("Italian translator installed", lambda: state()["machine"]["have"], 240)
    only_new(target)
    line, sentence = study(page)
    sync()
    storage(target, tree, line, sentence)
    delete_pack(target, page, peer, offer["name"], state)
