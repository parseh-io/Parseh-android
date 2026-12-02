# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive Parseh's own add flows with files in the Android system document picker."""
import json
import os
import subprocess
import sys
import uuid

from acceptance import document as make_document, until
from bridge_acceptance import tap


def run(target, page, stack, tmp, checkout, only=None):
    folder = tmp / "import-fixtures"
    folder.mkdir()
    fixture_run = subprocess.run([sys.executable, "-B", str(checkout / "tests/app_add_fixtures.py"), str(folder)],
                                 check=True, stdout=subprocess.PIPE, text=True, cwd=folder,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assets = json.loads(fixture_run.stdout.splitlines()[-1])
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=blue:s=64x64:d=6",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / "film.mp4")], check=True)
    assets["film.mp4"] = folder / "film.mp4"
    assets["photo.png"] = checkout / "lib/icons/apple-touch-icon.png"
    prefix = uuid.uuid4().hex[:6] + "-"
    for name in ("de-book.zip", "lesson.md", "deck.zip", "film.mp4", "sub.srt", "photo.png", "video.zip"):
        dest = "/sdcard/Download/" + prefix + name
        target.adb("push", str(assets[name]), dest)
        target.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                   "-d", "file://" + dest)
        stack.callback(target.adb, "shell", "rm", "-f", dest, check=False)

    def click(selector):
        js = "document.querySelector(" + json.dumps(selector) + ")"
        until(selector, lambda: page.js(f"!!{js} && !{js}.disabled && {js}.getClientRects().length > 0"))
        page.js(f"{js}.click(); true")

    def pick(selector, name):
        click(selector)
        if name == "photo.png":
            tap(target, "Choose from device")
        tap(target, prefix + name)

    def step(name, timeout=55):
        selector = json.dumps("#flow > #" + name + ".dk-shown")
        until(name, lambda: page.js(f"!!document.querySelector({selector})?.getClientRects().length"), timeout)

    next_button = "#flow [data-dk=next]"
    def open_note(base):
        notes = base.rstrip("/") + "/notes"
        doc = make_document(page.api, "Learning note", base=notes)
        page.goto(notes + "/doc/" + doc + "/edit")
        page.assert_mobile()
        until("mobile note editor", lambda: page.js("!!document.querySelector('#src') && !!window.__appEdit"))

    def book():
        page.goto("/m/books/add/")
        pick("#choose", "de-book.zip")
        step("s-what")
        until("archive examined", lambda: page.js("!!document.querySelector('#facts')?.textContent.trim()"))
        click(next_button)
        step("s-ready", 90)
        page.goto("/books/german/mini-de/reader/")
        page.assert_mobile()
        open_note("/books/german/mini-de")
        print("PASS: picked and imported a book bundle, built its reader on Android", flush=True)

    def document():
        page.goto("/m/docs/add/")
        click('.af-way[data-v=file]')
        page.js("addEventListener('unhandledrejection', e => { "
                "window.__importError = String(e.reason?.stack || e.reason) }, {once: true})")
        pick("#choose-files", "lesson.md")
        def imported_doc():
            return next((d for d in page.api("/studio/api/docs")["docs"] if d["title"] == "Ordering coffee"), None)
        def selected():
            error, row = page.js("[window.__importError, document.querySelector('#files li')?.innerText]")
            if error:
                raise AssertionError("Document picker returned; page rejected the selected file: " + error)
            return row
        until("selected Markdown file", selected)
        file_state = until("Markdown intake", lambda: page.js(
            "(() => {const row=document.querySelector('#files li'); "
            "return row && !/adding/i.test(row.innerText) && row.innerText;})()"))
        if "needs its header" in file_state:
            click("#files .dk-primary")
            until("document header", lambda: page.js("!!document.querySelector('#fh-title')"))
            page.js("document.querySelector('#fh-title').value='Ordering coffee'")
            click(".dk-sheet.dk-in .dk-primary")
        else:
            assert "added" in file_state, file_state
        doc = until("imported Markdown on the studio shelf", imported_doc)
        page.goto("/studio/doc/" + doc["id"])
        page.assert_mobile()
        page.goto("/studio/doc/" + doc["id"] + "/edit")
        click("#ae-more")
        click(".ae-moresheet.dk-in #ae-m-add")
        pick("#ae-a-picture", "photo.png")
        until("photo in studio draft", lambda: page.js("document.querySelector('#src').value.includes('(images/')"))
        if page.js("document.documentElement.dataset.keyboard === 'up' && "
                   "!document.querySelector('#ae-save').getClientRects().length"):
            target.adb("shell", "input", "keyevent", "BACK")
        click("#ae-save")
        until("photo saved with the document", lambda: "(images/" in json.dumps(page.api("/studio/api/docs/" + doc["id"])))
        print("PASS: imported Markdown, inserted a picked photo in the editor and saved", flush=True)

    def deck():
        page.goto("/m/decks/add/")
        click(".af-way[data-v=zip]")
        pick("#choose", "deck.zip")
        step("s-what")
        until("archive examined", lambda: page.js("!!document.querySelector('#facts')?.textContent.trim()"))
        click(next_button)
        step("s-ready", 90)
        href = page.js("document.querySelector('#r-open').getAttribute('href')")
        assert any(d for d in page.api("/exercises/api/decks")["decks"] if d["name"] == "Travel words")
        page.goto(href)
        click("#ad-add")
        # The tile's form opens once the sheet has settled; a click while it moves in is taken by nothing.
        form = "!!document.querySelector('.exa-sheet.dk-in .ex-author-field')"
        for _ in range(5):
            click('.exa-tile[data-type="flashcard:vocab"]')
            try:
                until("the vocabulary exercise's form", lambda: page.js(form), 6)
                break
            except AssertionError:
                continue
        else:
            until("the vocabulary exercise's form", lambda: page.js(form), 6)
        for label, value in [("Word or expression", "lantern"), ("Meaning", "a light in a case")]:
            page.js("""(() => {
                const label = [...document.querySelectorAll('.exa-sheet.dk-in .ex-author-field')]
                    .find(el => (el.querySelector('.exa-labeltext') || el.querySelector(':scope > span'))?.textContent.trim() === """
                    + json.dumps(label) + """);
                const field = label.querySelector('textarea,input[type=text]');
                field.value = """ + json.dumps(value) + """;
                field.dispatchEvent(new Event('input', {bubbles:true}));
            })()""")
        click(".exa-sheet .exa-save")
        deck_path = href.split("/exercises/deck/", 1)[1].strip("/")
        until("exercise saved in imported deck", lambda: len(page.api("/exercises/api/decks/" + deck_path)["items"]) > 2)
        for mode in ("study", "cram"):
            page.goto(href.rstrip("/") + "/" + mode)
            page.assert_mobile()
        print("PASS: picked a deck archive and created a vocabulary exercise in its editor", flush=True)

    def film():
        page.goto("/m/videos/add/")
        click(".af-way[data-v=file]")
        pick("#choose-film", "film.mp4")
        step("s-lang")
        until("film copied", lambda: page.js("document.querySelector('#film-send .af-sendline')?.textContent.includes('is in')"))
        page.js("const sel=document.querySelector('#v-lang'); sel.value='en'; sel.dispatchEvent(new Event('change',{bubbles:true}));")
        click(next_button)
        step("s-tr")
        pick("#choose-srt", "sub.srt")
        until("imported subtitles", lambda: page.js("document.querySelector('#v-tr').value.includes('-->')"))
        click(next_button)
        click("#gl .af-way[data-v=none]")
        step("s-empty")
        click(next_button)
        step("s-ready", 90)
        video = page.js("document.querySelector('#r-open').getAttribute('href')")
        click("#r-open")
        until("imported film in the local player", lambda: page.js("location.pathname") == video and
              page.js("!!document.querySelector('video')"))
        open_note(video)
        print("PASS: picked a film and subtitles and opened the local player", flush=True)

    def channel():
        page.goto("/m/videos/add/")
        click(".af-way[data-v=zip]")
        pick("#choose-zip", "video.zip")
        until("video archive examined", lambda: page.js("!document.querySelector('#zip-facts').hidden"))
        click(next_button)
        until("video archive imported", lambda: page.js("location.pathname === '/m/videos/' || "
              "!!document.querySelector('#flow > #s-ready.dk-shown')"), 90)
        if page.js("location.pathname") != "/m/videos/":
            page.goto("/m/videos/")
        channel = until("imported channel link on the mobile shelf",
                        lambda: page.js("document.querySelector('.m-chead[data-chan] a[href]')?.pathname"))
        assert channel and channel.startswith("/m/videos/"), "imported channel missing from the video shelf"
        page.goto(channel.replace("/m/videos/", "/youtube/c/", 1), channel)
        page.assert_mobile()
        assert page.js("!!document.querySelector('a[href^=\"/youtube/v/\"]')")
        print("PASS: opened the imported channel through its mobile redirect", flush=True)

    failures = []
    for name, check in [('book', book), ('document', document), ('deck', deck), ('film', film), ('channel', channel)]:
        if only is None or only == name:
            try:
                check()
            except Exception as error:
                try:
                    print("Import screen:", page.js("[location.pathname, document.body.innerText.slice(-900)]"), flush=True)
                except Exception:
                    pass
                error.add_note("Android import: " + name)
                print(f"FAIL: {name} import: {error}", flush=True)
                failures.append(error)
    if failures:
        raise ExceptionGroup("Android content imports", failures)
