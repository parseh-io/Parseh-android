# SPDX-License-Identifier: GPL-3.0-or-later
"""A chatbot's answer shared to Parseh from another app (build 4, A4). Parseh's door POST /__answers/incoming
takes it, and Parseh opens the page it names (Parseh's docs/chatbot-round-trip.md, section 3):

  * one page waiting: a whole video's answer file (300 captions, several MB) lands on that page;
  * a text shared, not a file: the same, through EXTRA_TEXT;
  * several pages waiting: the page that asks which one; none waiting: the page that says the answer is kept;
  * two files at once: both kept, in order, and the last one's page opens;
  * Parseh not running: the share starts it and still opens the page;
  * bytes that are not text: Parseh's own words in a toast, and nothing opens."""
import hashlib
import json
import subprocess
import time
import urllib.parse

from acceptance import APP, SENDER, until

VIDEO = "add:video"
BOOK = "llm:chunk:/books/persian/mini-fa/reader/"


def answer_file(captions, pad=0):
    """A whole video's glosses as a chatbot's .json answer: one entry per caption, Persian and Latin."""
    entries = [{"n": n, "text": "سلام دنیا %d" % n, "gloss": "hello world %d" % n, "note": "x" * pad}
               for n in range(1, captions + 1)]
    return json.dumps({"format": "parseh-glosses", "captions": entries}, ensure_ascii=False).encode("utf-8")


def place(target, name, data):
    """Into the sender's cache/answers/, where it shares from (the sender is a debuggable test app)."""
    target.adb("shell", "run-as", SENDER, "mkdir", "-p", "cache/answers")
    subprocess.run(["adb", "-s", target.serial, "exec-in", "run-as", SENDER, "sh", "-c",
                    "cat > cache/answers/'%s'" % name], input=data, check=True)


def toasts(target):
    return target.adb("shell", "dumpsys", "notification", "--noredact")


def front(target):
    rows = target.adb("shell", "dumpsys", "activity", "activities").splitlines()
    for row in rows:
        if "topResumedActivity" in row or "mResumedActivity" in row:
            return row
    return ""


def share(target, scenario, files):
    target.adb("shell", "am", "start", "-f", "0x14000000", "-n", SENDER + "/.ReaderActivity",
               "--es", "scenario", scenario, "--es", "files", ",".join(files))


def waiting(page, key, href, title):
    page.api("/__drafts/" + urllib.parse.quote(key, safe=""),
             {"value": {"i": 6, "waiting": {"href": href, "title": title}}}, method="PUT")


def forget(page, key):
    page.api("/__drafts/" + urllib.parse.quote(key, safe=""), method="DELETE", expected=(200, 204, 404))


def opened(page, before, path):
    """Parseh is in front, in a new document at PATH (with its query), and says which answer it was given."""
    def arrived():
        try:
            # The address as loaded: a page that takes its answer drops ?answer= from the address bar.
            origin, where, query, state = page.js("(() => { const u = new URL(performance.getEntriesByType("
                                                  "'navigation')[0]?.name || location.href); return "
                                                  "[performance.timeOrigin, u.pathname, u.search, "
                                                  "document.readyState] })()")
        except RuntimeError:
            return None
        return (where, query) if origin != before and where == path and state == "complete" else None
    return until("Parseh opened " + path, arrived, 90)


def token_of(query):
    values = urllib.parse.parse_qs(query.lstrip("?"))
    return (values.get("answer") or values.get("token"))[0]


def run(target, page, stack):
    big = answer_file(300, pad=12000)               # a whole video's answer: about 3.7 MB
    small = answer_file(40)
    second = answer_file(41)
    for name, data in (("whole-video.json", big), ("batch.md", small), ("batch-2.txt", second),
                       ("photo.txt", bytes(range(256)) * 64)):
        place(target, name, data)
    for key in (VIDEO, BOOK):
        forget(page, key)

    # One page waiting: a whole video's answer file lands on it, whole.
    waiting(page, VIDEO, "/m/videos/add/", "Add a video")
    page.goto("/m/books/")
    before = page.js("performance.timeOrigin")
    started = time.time()
    share(target, "answer-file", ["whole-video.json"])
    where, query = opened(page, before, "/m/videos/add/")
    took = time.time() - started
    token = token_of(query)
    kept = page.api("/__answers/" + token)
    text = kept.get("text") if isinstance(kept, dict) else kept
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == hashlib.sha256(big.decode("utf-8").encode("utf-8")).hexdigest(), \
        "the answer arrived changed (%d of %d characters)" % (len(text), len(big.decode("utf-8")))
    assert kept.get("for") == VIDEO, {k: kept.get(k) for k in ("for", "claimed", "chars")}
    assert APP + "/.MainActivity" in front(target), front(target)
    print("PASS: a whole video's answer file (%.1f MB) shared from another app opened its waiting page in %.1f s"
          % (len(big) / 1048576, took), flush=True)

    # A shared text, not a file. (The real add page rewrites its draft once open: wait again from a shelf.)
    page.goto("/m/books/")
    waiting(page, VIDEO, "/m/videos/add/", "Add a video")
    before = page.js("performance.timeOrigin")
    share(target, "answer-text", ["batch.md"])
    where, query = opened(page, before, "/m/videos/add/")
    kept = page.api("/__answers/" + token_of(query))
    assert (kept.get("text") if isinstance(kept, dict) else kept) == small.decode("utf-8")
    print("PASS: a shared text reached the waiting page", flush=True)

    # Two files at once: each kept, in order; the last one's page opens.
    page.goto("/m/books/")
    waiting(page, VIDEO, "/m/videos/add/", "Add a video")
    before = page.js("performance.timeOrigin")
    share(target, "answer-files", ["batch.md", "batch-2.txt"])
    where, query = opened(page, before, "/m/videos/add/")
    last = page.api("/__answers/" + token_of(query))
    assert (last.get("text") if isinstance(last, dict) else last) == second.decode("utf-8"), "not the last file's page"
    print("PASS: two shared files were both taken, and the last one's page opened", flush=True)

    # Several pages waiting: Parseh asks which one.
    page.goto("/m/books/")
    waiting(page, VIDEO, "/m/videos/add/", "Add a video")
    waiting(page, BOOK, "/books/persian/mini-fa/reader/", "Mini Persian")
    before = page.js("performance.timeOrigin")
    share(target, "answer-file", ["batch.md"])
    opened(page, before, "/__answers/choose")
    assert "/m/videos/add/" in page.js("document.body.innerHTML")
    print("PASS: with two pages waiting, the shared answer opened the page that asks which one", flush=True)

    # No page waiting: the answer is kept, and the page says so.
    for key in (VIDEO, BOOK):
        forget(page, key)
    before = page.js("performance.timeOrigin")
    share(target, "answer-file", ["batch.md"])
    opened(page, before, "/__answers/choose")
    assert "No page is waiting" in page.js("document.body.innerText"), page.js("document.body.innerText")[:300]
    print("PASS: with no page waiting, the shared answer was kept and its page said so", flush=True)

    # Bytes that are not text: Parseh's words in a toast; nothing opens.
    target.adb("shell", "am", "start", "-n", SENDER + "/.ReaderActivity")
    share(target, "answer-file", ["photo.txt"])
    until("Parseh's refusal in a toast", lambda: "UTF-8" in toasts(target) or "not text" in toasts(target), 30)
    time.sleep(2)
    assert SENDER + "/" in front(target), "a refused answer opened Parseh: " + front(target)
    print("PASS: bytes that are not text were refused in Parseh's words, and nothing opened", flush=True)

    # Parseh not running: the share starts it, and its page opens.
    page.goto("/m/books/")
    waiting(page, VIDEO, "/m/videos/add/", "Add a video")
    target.adb("shell", "am", "force-stop", APP)
    until("Parseh stopped", lambda: not target.pid(), 30)
    started = time.time()
    share(target, "answer-file", ["whole-video.json"])
    page = target.page(stack)
    until("Parseh opened the waiting page from a cold start",
          lambda: page.js("new URL(performance.getEntriesByType('navigation')[0]?.name || location.href)"
                          ".pathname + new URL(performance.getEntriesByType('navigation')[0]?.name || "
                          "location.href).search").startswith("/m/videos/add/?answer="), 120)
    print("PASS: with Parseh not running, the shared answer started it and opened its page in %.1f s"
          % (time.time() - started), flush=True)
    forget(page, VIDEO)
    return page
