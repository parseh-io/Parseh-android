# SPDX-License-Identifier: GPL-3.0-or-later
"""Cold doors, last-known drawings and delayed housekeeping in the real Android WebView."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time

from acceptance import APP, pair_partner, start_partner, until
from locked_sync import Computer, MIB, STORE
from responsive import TAP_LIMIT_MS


def fixture(checkout, *args):
    """Run upstream's generator without writing bytecode into the fixture checkout."""
    subprocess.run([sys.executable, "-B", str(checkout / "tests/app_device.py"), *args],
                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), check=True, stdout=subprocess.DEVNULL)


def owner_shelf(checkout, tree):
    """Select only the owner's units, leaving out the miniature seeds they were made from."""
    fixture(checkout, "build", tree, "seeded")
    fixture(checkout, "owner-shelf", tree)
    books = sorted((tree / "root/books").glob("*/owner-*"), key=lambda p: p.name)
    videos = list((tree / "root/youtube/videos").glob("*/*/video.json"))
    decks = sorted((tree / "exercises").glob("*/owner-deck-*"))
    docs = list((tree / "library").glob("*/owner-note-*"))
    assert (len(books), len(videos), len(docs)) == (6, 27, 172)
    assert [len(list((d / "items").glob("*.json"))) for d in decks] == [1700, 1500, 240]

    # Upstream uses the six numbers as media sizes, copies the miniature chapters and
    # rounds large recordings down to whole 64 MiB files. Give the readers their actual
    # chunk counts too, and supply the missing bytes of the 820 MiB of narration.
    for book, count in zip(books, (548, 244, 27, 4, 1, 2)):
        chapter = book / "ch1.tex"
        chunk = next(s for s in chapter.read_text().splitlines() if s.startswith(r"\ch{"))
        chapter.write_text("\\chapopen{1}\n" + "".join(
            "\\parstart{%d.1}{Notes}\n\\parnum{%d.1}\n\\begin{frank}\n%s\n\\end{frank}\n\\parend\n"
            % (i, i, chunk) for i in range(1, count + 1)))
        subprocess.run([sys.executable, "-B", "lib/tex2html.py", "--book", str(book)],
                       check=True, cwd=checkout, stdout=subprocess.DEVNULL)
    total = sum(p.stat().st_size for book in books for p in (book / "audio").glob("*.mp3"))
    with (books[0] / "audio/narration-extra.mp3").open("wb") as f:
        while total < 820 * MIB:
            total += f.write(os.urandom(min(4 * MIB, 820 * MIB - total)))
    assert total == 820 * MIB
    print("Owner shelf: 6 books (548/244/27/4/1/2 chunks, 820 MiB MP3), 27 videos, "
          "172 documents, 1700/1500/240 exercises", flush=True)
    for path in books + [v.parent for v in videos]:
        yield path, path.relative_to(tree / "root")
    for path in decks + docs:
        name = path.relative_to(tree)
        yield path, Path("markdown") / name if path in docs else name


def install_shelf(target, checkout, tree):
    # Only data directories, streamed directly to the debuggable app. No second
    # copy of the 900+ MiB archive on either the device or the build machine.
    entries = list(owner_shelf(checkout, tree))
    cmd = ["adb", "-s", target.serial, "shell", "-T", "run-as", APP, "tar", "-C", STORE, "-xf", "-"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as child:
        with tarfile.open(fileobj=child.stdin, mode="w|", format=tarfile.USTAR_FORMAT) as dest:
            for path, name in entries:
                dest.add(path, arcname=str(name))
        child.stdin.close()
        assert child.wait(timeout=90) == 0
    for folder, filename, n in (("books", "book.json", 6), ("youtube/videos", "video.json", 27),
                                ("exercises", "deck.json", 3), ("markdown/library", "source.md", 172)):
        paths = target.adb("shell", "run-as", APP, "find", STORE + folder, "-name", filename)
        assert len(paths.splitlines()) == n, (folder, len(paths.splitlines()), n)
    for i, expected in enumerate((1700, 1500, 240)):
        folder = STORE + f"exercises/english/owner-deck-{i}/items"
        paths = target.adb("shell", "run-as", APP, "find", folder, "-name", "'*.json'")
        assert len(paths.splitlines()) == expected, (folder, len(paths.splitlines()), expected)


# Each element belongs to the specific content under test. Only actionable
# snapshots (the pair, partner cards and deck cards) should be inert.
HUB = ("/", ".hub-mobile template[data-hub-count=nbooks][data-filled]", False, ["/__hub/counts"])
WORDS = ("/words/?all", ".wd-langs a", False, ["/words/api/overview"])
PAIR = ("/words/it-en/", "[data-pack-state=current]", True, ["/words/api/state"])
SETTINGS = ("/m/settings/", "[data-said=devices]", False, ["/m/settings/api/summary"])
DEVICES = ("/m/settings/devices/", "[data-partner] h3", True,
           ["/settings/api/devices/state", "/settings/api/devices/overview"])
DECKS = ("/exercises/", "#deck-cards > *", True, ["/api/decks"])


def drawing(page, spec, stale=False):
    path, selector, inert, routes = spec
    if stale:
        # DevTools holds only the network requests for the new data. The page,
        # its code and every answer are the unmodified ones from the APK.
        page.cdp("Fetch.enable", patterns=[{"urlPattern": "*" + route + "*"} for route in routes])
    try:
        page.goto(path, path.split("?")[0])
        content = """(() => {
          const n = document.querySelector(%s);
          const el = n?.matches('template') ? n.previousElementSibling : n;
          if (!el?.textContent.trim() || !el.getClientRects().length) return null;
          const mark = el.closest('[data-last-known]');
          return {text: el.textContent.trim().slice(0,80), stale: !!mark, inert: !!el.closest('[inert]'),
                  opacity: mark && Number(getComputedStyle(mark).opacity),
                  transient: document.documentElement.hasAttribute('data-parseh-away') ||
                    !!document.querySelector('[data-last-known] .as-away, [data-last-known] .as-ok') ||
                    [...document.querySelectorAll('[data-last-known]')].some(e =>
                    /syncing now|cannot be reached|● reachable|not answer just now|offline/i.test(e.innerText || ''))};
        })()""" % json.dumps(selector)
        if stale:
            old = until(path + " cached drawing", lambda: page.js(content), 8)
            assert old["stale"] and old["inert"] == inert and not old["transient"], (path, old)
            assert 0 < old["opacity"] < 1, (path, old)
            origin = page.js("performance.timeOrigin")
    finally:
        if stale:
            page.cdp("Fetch.disable")

    # The live drawing once it has stayed the same for a second: a page adds to it what comes after its own answer
    # (the Words list's "no pack here or on <computer>" waits for the take bar's requests), and the last-known copy
    # kept the page as it was left, with those additions.
    seen = {}

    def live():
        row = page.js(content)
        if not (row and not row["stale"] and not row["inert"]):
            seen.clear()
            return None
        if seen.get("row") != row:
            seen.update(row=row, since=time.monotonic())
            return None
        return row if time.monotonic() - seen["since"] >= 1 else None

    now = until(path + " live drawing", live, 90)
    if stale:
        assert page.js("performance.timeOrigin") == origin, path
        if spec != SETTINGS:
            assert old["text"] == now["text"], (path, old, now)
        print("PASS: last-known then live in place", path, flush=True)


def cold(target, stack):
    target.adb("shell", "am", "force-stop", APP)
    target.open()
    return target.page(stack)


def repaired(target):
    doc = target.adb("shell", "run-as", APP, "cat", STORE + "markdown/latex/owners.json", check=False)
    data = json.loads(doc) if doc.startswith("{") else {}
    if isinstance(data.get("owners", {}).get("__repair__"), list):
        return data["repaired"]
    return 0


def last_launch(target, page, stack, apk, tmp, checkout):
    host = Computer(tmp)

    def prepare(tree):
        host.prepare(tree)
        fixture(checkout, "words-pack", tree / "corpus/it-en.words.db", "0", "under")

    port, api = start_partner(stack, apk, tmp, prepare, Path(__file__).with_name("paced_computer.py").resolve())
    page.api("/m/holds/api/light", {"kinds": {"video": False}})
    peer = pair_partner(target, page, stack, port, api)
    page.api("/settings/api/devices/sync-now", {"partner": peer})

    def state():
        return page.api("/words/api/state?code=it&gloss=en")

    until("pack offered by the computer", lambda: state().get("offers"), 90)
    page.api("/words/api/pack-get", {"code": "it", "gloss": "en", "from": peer})
    until("Italian pack on device", lambda: state()["pack"]["state"] == "current", 90)
    for spec in (WORDS, PAIR, SETTINGS, DEVICES, HUB):
        drawing(page, spec)

    target.adb("shell", "am", "force-stop", APP)
    _, sha = host.seed("film", "launch-film", 8 * MIB, 1.5)
    previous = repaired(target)
    target.open()
    page = target.page(stack)
    until("launch sync moving bytes", lambda: host.chunks({sha}), 90)
    assert repaired(target) == previous, "tidied before launch sync"
    for spec in (HUB, WORDS, PAIR, SETTINGS, DEVICES):
        drawing(page, spec, stale=True)
    # Keep a real page busy beyond the old fixed two-second delay.
    for _ in range(6):
        page.api("/__hub/counts")
        time.sleep(.45)
    assert repaired(target) == previous, "tidied with pages still active"

    def settled():
        running = any(w["what"] == "sync" for w in page.api("/__work")["work"])
        if running:
            assert repaired(target) == previous, "tidied while launch sync was running"
        return not running

    until("launch sync complete", settled, 120)
    until("new LaTeX owners repair", lambda: repaired(target) > previous, 130)
    print("PASS: launch sync and pages before LaTeX cache repair", flush=True)


def first_tap(target, stack, href, shown):
    # SharedPreferences.apply writes asynchronously. Let the return to the hub
    # reach disk before killing the process, outside the timed interval. The new
    # file can read "/" while Android is still syncing it: until the sync ends,
    # the previous page is kept as MainActivity.xml.bak, and a process killed then
    # reopens that page, because Android restores the backup on the next start.
    # So the write is final only once "/" is there and the backup is gone.
    until("hub saved for the next cold launch", lambda: target.adb(
        "shell", "run-as", APP, "sh", "-c",
        "'test ! -e shared_prefs/MainActivity.xml.bak && cat shared_prefs/MainActivity.xml'",
        check=False).count('<string name="page">/</string>') == 1, 10)
    page = cold(target, stack)
    assert page.js("location.pathname") == "/", (href, page.js("location.pathname"))
    x, y, age, sent = page.js("""(() => {
        const a = document.querySelector('a.m-door[href="%s"]');
        a.scrollIntoView({block:'center', behavior:'instant'});
        const r = a.getBoundingClientRect();
        return [r.x + r.width/2, r.y + r.height/2, Math.round(performance.now()), Date.now()];
    })()""" % href)
    start = time.monotonic()
    page.cdp("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": x, "y": y}])
    page.cdp("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
    while time.monotonic() - start < 10:
        try:
            timing = page.js("""(() => {
              if (location.pathname === '/' || !document.body || !(%s)) return null;
              const p = performance.getEntriesByName('first-contentful-paint')[0];
              const n = performance.getEntriesByType('navigation')[0];
              if (!p || !n) return null;
              const nav = performance.timeOrigin - %d;
              return {navigation: Math.round(nav), first_byte: Math.round(nav + n.responseStart),
                      paint: Math.round(nav + p.startTime), list: Math.round(nav + performance.now())};
            })()""" % (shown, sent))
            if timing:
                break
        except RuntimeError as e:
            if "context" not in str(e).lower():
                raise
        time.sleep(.02)
    else:
        raise AssertionError((href, "no list after one tap", page.js("[location.pathname,document.body?.innerText.slice(0,250)]")))
    timing["host"] = round(1000 * (time.monotonic() - start))
    print(f"Cold {href} tapped {age} ms into hub, ms from tap: {timing}", flush=True)
    page.goto("/")
    return timing


def run(target, page, stack, apk, tmp, fixture_checkout):
    checkout = shutil.copytree(fixture_checkout.resolve(), tmp / "fixtures",
                               ignore=shutil.ignore_patterns(".git", "__pycache__"))
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    with ExitStack() as paired:
        last_launch(target, page, paired, apk, tmp, checkout)
    # Separate the large-shelf measurement from the preceding paired test so a
    # launch cannot upload the synthetic recordings or inherit any cached pages.
    target.adb("shell", "pm", "clear", APP)
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    target.open()
    target.page(stack)
    target.adb("shell", "am", "force-stop", APP)
    install_shelf(target, checkout, tmp / "shelf")
    target.open()
    page = target.page(stack)
    # This is a returning launch. Warm each door once on this installation,
    # including the Words language list. None of these visits is timed.
    for path in ("/m/books/", "/m/videos/"):
        page.goto(path)
    drawing(page, WORDS)
    drawing(page, DECKS)
    drawing(page, HUB)
    page = cold(target, stack)
    drawing(page, DECKS, stale=True)
    page.goto("/")
    times = {href: first_tap(target, stack, href, content) for href, content in (
        ("/books/", "document.body.innerText.includes('(owner 0)')"),
        ("/youtube/", "/Channel 0|Owner video/.test(document.body.innerText)"),
        ("/exercises/", "document.body.innerText.includes('Owner deck 0')"),
        ("/words/", "document.querySelector('.wd-langs a, [data-pack-state]')"))}
    # Android's existing one-second first-paint limit and the independent
    # upstream app_doors.mjs bound for drawing the populated list.
    assert all(t["paint"] <= TAP_LIMIT_MS and t["list"] <= 5000 for t in times.values()), times
    print("PASS: first touch after four cold launches on owner-sized shelf", times, flush=True)
