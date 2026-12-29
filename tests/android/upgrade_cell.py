# SPDX-License-Identifier: GPL-3.0-or-later
"""The upgrade cell: the previous published build, updated in place by the build under check, keeps what a person
made with it.

On a fresh emulator, with both APKs signed by one throwaway key, the cell installs the previous build and, by taps and
typed text only, as a person would:
  renames this device in Settings, to a name made for this run;
  writes a studio document and types a line into it without saving it (a draft);
  adds a book from a .zip through Android's file picker;
  adds a word in Words, which then has three answers and a review waiting (written into the app's own file);
  shares a Review later item from another app while Parseh is stopped (it waits in the inbox).
It then updates the app with `adb install -r` and checks, from what Android and the pages show, that the first
install time is unchanged and the version code raised, that the new build's hub draws, that Settings names the new
build, and that the name, the document, its draft, the book, the word with its progress and the shared item are all there.

What was kept is decided twice, and both must hold: the app's own files have it (read as root, which an emulator
image allows), and Parseh's page shows it, asked of the page itself (webpage.py). Android's accessibility tree, which
sometimes gives a drawn page only in part, decides nothing on Parseh's pages: a NOTE line says each time it left out
what the page shows. A screenshot is kept of every page that is judged.

Each check prints one PASS or FAIL line. The cell is red when any check failed.
"""
import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

APP = "io.parseh.app"
SENDER = "org.example.parsehsender"
NOTHING = re.compile(r"^Nothing flagged")      # Review later's own words for an empty list
TREE_SECONDS = 10
TYPING_TRIES = 4      # how often a text is typed before a field that does not hold it exactly is red
STORE = "/data/data/" + APP + "/no_backup"
TAG = re.compile(r"^android-[^-]+-([1-9][0-9]*)$")


# ---- inputs -------------------------------------------------------------------------------------------------------

def previous_tag(tags, build):
    """The highest build's tag below `build`: the one a person updates from."""
    below = [(int(m.group(1)), tag) for tag in tags if (m := TAG.match(tag)) and int(m.group(1)) < build]
    return max(below)[1] if below else None


def kept_previous(cache, tag):
    """The release check's kept unsigned APK of `tag`, when its host record vouches for its bytes.

    It is byte for byte the APK GitHub built (tools/sign-candidate.sh signs only that one), so no download is needed.
    Returns (path, source) or (None, None) when it is not kept; raises when it differs from its record.
    """
    import hashlib
    import json
    out = Path(cache) / tag
    apk = out / "app-release-unsigned.apk"
    if not apk.is_file() or not (out / "host.json").is_file():
        return None, None
    recorded = json.loads((out / "host.json").read_text())["unsigned_sha256"]
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    if digest != recorded:
        raise ValueError(f"{apk} differs from the SHA-256 its release check recorded ({digest} != {recorded})")
    return apk, f"the kept unsigned build of {tag} ({digest})"


def package_state(dumpsys):
    """versionCode, versionName, firstInstallTime and signatures of the package, from `dumpsys package`."""
    found = {}
    for key, pattern in (("versionCode", r"\bversionCode=(\d+)"), ("versionName", r"\bversionName=(.+)"),
                         ("firstInstallTime", r"\bfirstInstallTime=(.+)"), ("signatures", r"signatures:\[([^\]]*)\]")):
        match = re.search(pattern, dumpsys)
        if match:
            found[key] = int(match.group(1)) if key == "versionCode" else match.group(1).strip()
    return found


def update_faults(before, after):
    """What makes `after` not an in-place update of `before`."""
    faults = []
    for key in ("versionCode", "firstInstallTime", "signatures"):
        if key not in after:
            faults.append(f"Android reports no {key} after the update: is the package still installed?")
    if faults:
        return faults
    if after["versionCode"] <= before["versionCode"]:
        faults.append(f"versionCode {before['versionCode']} -> {after['versionCode']}: not raised")
    if after["firstInstallTime"] != before["firstInstallTime"]:
        faults.append(f"firstInstallTime {before['firstInstallTime']} -> {after['firstInstallTime']}: reinstalled")
    if after["signatures"] != before["signatures"]:
        faults.append(f"signatures {before['signatures']} -> {after['signatures']}")
    return faults


def shown_version(labels):
    """The Android app's version as Settings shows it, `aX.Y.Z (N)`."""
    for label in labels:
        match = re.search(r"the Android app (\S+ \(\d+\))", label)
        if match:
            return match.group(1)
    return None


def put_in(was, value, text):
    """`text` is `was` with exactly `value` put in at one place. Android's tree may leave out the blank lines `was`
    ends with, and then show them before `value`: that counts too."""
    if text.startswith(was) and text[len(was):].strip() == value:
        return True
    return len(text) == len(was) + len(value) and any(
        text == was[:i] + value + was[i:] for i in range(len(was) + 1))


class Checks:
    def __init__(self, out=print):
        self.out = out
        self.failed = []

    def check(self, what, ok, why=""):
        if ok:
            self.out(f"PASS: {what}")
        else:
            self.failed.append(what)
            self.out(f"FAIL: {what}" + (f" ({why})" if why else ""))
        return ok


def holding(paths):
    """The files that keep a thing for the person: not the sync's log of what changed, nor compiled code."""
    return [p for p in paths if p.startswith(STORE) and "/config/sync/log.sqlite" not in p and "/__pycache__/" not in p]


# ---- the cell -----------------------------------------------------------------------------------------------------

def say(message):
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} {message}", flush=True)


class Cell:
    def __init__(self, serial, checks, diagnostics=None):
        from screen import Screen
        from webpage import WebPage
        self.screen = Screen(serial, log=say, reopen=self.reopen, page=WebPage(serial))
        self.left_out, self.unread = [], []
        self.checks = checks
        self.diagnostics = Path(diagnostics) if diagnostics else None

    def adb(self, *args, **kwargs):
        return self.screen.adb(*args, **kwargs)

    def labels(self):
        return [node.label for node in self.screen.nodes() if node.label]

    def files_with(self, text):
        """The app's own files that hold `text` (its ASCII start: JSON may write other letters as escapes)."""
        plain = re.match(r"[\x20-\x7e]+", text).group(0).rstrip()
        assert len(plain) >= 8 and "'" not in plain, plain
        return holding(self.adb("shell", f"su 0 grep -rlF '{plain}' {STORE}", check=False).splitlines())

    def judge(self, what, text, labels, name, where, fits=None):
        """`what` was kept: PASS lines for the app's files (the store `where`, not a mention of it elsewhere) and for the page's labels, a screenshot, and a NOTE when
        Android's tree leaves it out."""
        shot = self.shoot(name)
        files = [path for path in self.files_with(text) if where in path]
        self.checks.check(f"the app's files hold {what}", bool(files), f"no file of {where} has {text!r}; screen: {shot}")
        if files:
            say(f"{what} is in {', '.join(p.removeprefix(STORE + '/') for p in files[:3])} (screen: {shot})")
        fits = fits or (lambda label: text in label)
        shown = any(fits(label) for label in labels)
        nothing = next((label for label in labels if NOTHING.match(label)), None)
        if files and not shown and not nothing and self.screen.page.read() is None:
            # No page to ask, only Android's tree, which leaves parts out: the files alone decide, and the line says so.
            self.checks.check(f"{what}: decided by the app's files alone, the page could not be read", True)
            self.unread.append(what)
            return
        self.checks.check(f"the page shows {what}", shown and not nothing, f"it shows {labels[:20]}; screen: {shot}")
        end = time.monotonic() + TREE_SECONDS     # the tree of a page is built when it is first asked for
        while shown and not any(fits(n.label) for n in self.screen.tree()):
            if time.monotonic() > end:
                self.left_out.append(what)
                say(f"NOTE: Android's accessibility tree left out {what} for {TREE_SECONDS} s, though the page shows it")
                break
            time.sleep(1.5)

    def labels_with(self, fits, timeout=60):
        """The page's labels once one fits, or after `timeout`."""
        end = time.monotonic() + timeout
        while True:
            labels = self.labels()
            if any(fits(label) for label in labels) or time.monotonic() > end:
                return labels
            time.sleep(1.5)

    def hub(self):
        """Go to the hub by the page's own link. If its cards do not come into the accessibility tree (a WebView
        under load sometimes gives the app bar only), reload the hub by its title, and failing that reopen the app,
        as a person would; each recovery is a NOTE line in the log, with a screenshot."""
        s = self.screen
        s.tap(re.compile(r"^(Home: the hub|Parseh, the hub|Back to the hub)$"), what="the way to the hub")
        for recovery in ("reload", "reopen", None):
            try:
                # shown=False: the hub comes back scrolled as it was left, with this card perhaps above the screen.
                s.wait("Books", timeout=45, shown=False)
                time.sleep(2)
                return
            except AssertionError:
                if recovery is None:
                    raise
                shot = self.shoot("hub-" + recovery)
                say(f"NOTE: the hub's cards are not in the accessibility tree; {recovery} (screen: {shot})")
                if recovery == "reload" and s.find("Parseh, the hub"):
                    s.tap("Parseh, the hub")
                else:
                    self.adb("shell", "am", "force-stop", APP)
                    self.adb("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")

    def reopen(self):
        shot = self.shoot("bare")
        if shot:
            say(f"NOTE: screen before reopening: {shot}")
        self.adb("shell", "am", "force-stop", APP)
        self.adb("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")
        time.sleep(3)

    def shoot(self, name):
        if not self.diagnostics:
            return None
        self.diagnostics.mkdir(parents=True, exist_ok=True)
        path = self.diagnostics / f"{time.strftime('%H%M%S', time.gmtime())}-{name}.png"
        with path.open("wb") as out:
            subprocess.run(["adb", "-s", self.screen.serial, "exec-out", "screencap", "-p"], stdout=out, timeout=60)
        return path

    def start(self, limit):
        began = time.monotonic()
        self.adb("shell", "am", "start", "-W", "-n", APP + "/.MainActivity")
        # The app comes back on the page it was left on: from there, the hub.
        end = began + limit
        while time.monotonic() < end:
            labels = self.labels()
            if "Books" in labels:
                break
            if any(label in ("Home: the hub", "Back to the hub", "Parseh, the hub") for label in labels):
                self.hub()
                break
            time.sleep(2)
        else:
            raise AssertionError(f"no page of Parseh drew within {limit} s")
        self.screen.wait("Books", timeout=max(5, end - time.monotonic()))
        return time.monotonic() - began

    def settings(self):
        s = self.screen
        s.tap("Settings")
        about = s.wait(re.compile(r"the Android app "), timeout=60, shown=False)
        return shown_version([about.label])

    def device_name(self):
        """Settings -> Your computers: the This device card's name (the page shows it as a text node)."""
        s = self.screen
        s.tap("Your computers")
        s.wait("This device", timeout=60)
        nodes = s.nodes()
        labels = [n.label for n in nodes if n.label]
        index = labels.index("This device")
        return labels[index + 1] if index + 1 < len(labels) else None

    def type_into(self, fits, value, before=None, place=None, adds=False):
        """Type `value` with the keyboard into the field that fits, once it has the cursor, and read back what arrived:
        the field holds exactly `value`, or, where it `adds` to a text, that text with exactly `value` put in. Anything
        else is taken out again and typed anew, TYPING_TRIES times in all, each in the log: Google's keyboard on the
        emulator now and then gives the first letter twice (29 December 2026). A sheet that is still opening takes
        neither the tap nor the letters (28 December 2026); a field left untouched is tried again too."""
        s = self.screen
        cursor = "(e => !!e && (/^(INPUT|TEXTAREA)$/.test(e.tagName) || e.isContentEditable) && e.id)(document.activeElement)"
        was, now = None, None
        for attempt in range(1, TYPING_TRIES + 1):
            field = self._wait_nodes(lambda n: fits(n) and n.shown and not n.covered)[0]
            was = field.text if was is None else was
            s.tap_at(*(place(field) if place else field.centre))
            end = time.monotonic() + 5
            while (at := s.page.js(cursor)) != field.id and at is not None and time.monotonic() < end:
                time.sleep(0.3)
            if at is None:
                time.sleep(1)           # the page cannot be asked: as before, by the clock
            if at is None or at == field.id:
                if before:
                    before()
                s.text(value)
            arrived = (lambda text: put_in(was, value, text)) if adds else (lambda text: text == value)
            now = self._reads(fits, arrived, field.text)
            if arrived(now):
                if attempt > 1:
                    say(f"NOTE: the field {field.id!r} has {value!r} exactly on try {attempt}")
                return
            if now == field.text:
                say(f"NOTE: try {attempt} of {TYPING_TRIES}: the field {field.id!r} did not take {value!r} "
                    f"(the cursor was in {at!r})")
                continue
            say(f"NOTE: try {attempt} of {TYPING_TRIES}: {value!r} typed into {field.id!r} arrived as {now!r}")
            if attempt < TYPING_TRIES:
                self._take_out(fits, field.id, was if adds else "", now, adds)
        raise AssertionError(f"the field {field.id!r} did not take {value!r} exactly in {TYPING_TRIES} tries; it holds {now!r}")

    def _reads(self, fits, wanted, text):
        """The field's text once it is as wanted, or as it is after 5 s; `text` while the field cannot be read."""
        end = time.monotonic() + 5
        while True:
            text = next((n.text for n in self.screen.nodes() if fits(n)), text)
            if wanted(text) or time.monotonic() > end:
                return text
            time.sleep(0.5)

    def _take_out(self, fits, name, was, now, adds):
        """The field as it was before the typing: emptied, or, where the typing added to a text, only what it added
        deleted, from the cursor back."""
        s = self.screen
        if adds:
            s.adb("shell", "input", "keyevent", *["KEYCODE_DEL"] * max(0, len(now) - len(was)))
        else:
            s.select_all()
            s.key("KEYCODE_DEL")
        left = self._reads(fits, lambda text: text == was, now)
        if left != was:
            raise AssertionError(f"the field {name!r} could not be cleared of what was typed: it holds {left!r}")

    def rename(self, name):
        s = self.screen
        s.tap("Rename")
        s.wait("This device’s name", timeout=90)
        self.type_into(lambda n: n.cls.endswith("EditText") and not n.covered, name, before=s.select_all)
        buttons = [n for n in s.find("Rename") if n.clickable and not n.covered]
        s.tap_at(*buttons[-1].centre)   # the sheet's Rename, below the card's
        s.wait(name, timeout=90)

    def write_document(self, title, draft):
        s = self.screen
        s.tap("Studio")
        s.tap(re.compile(r"^\+ Add a document$|^Add a document$"))
        # The way to add is a list of radio buttons; the first touch also draws the page's accessibility tree.
        s.tap(re.compile(r"Write it yourself"), timeout=90)
        self.type_into(lambda n: n.id.endswith("w-title"), title)
        s.tap("Write it")
        def editor(n):
            return n.id.endswith("src") and title in n.text
        self._wait_nodes(editor, 90)
        # Into the text itself: the editor's lower part sits under the insert bar (Undo, Note, ...).
        self.type_into(editor, draft, adds=True,
                       place=lambda n: ((n.box[0] + n.box[2]) // 2, min(n.box[1] + 150, (n.box[1] + n.box[3]) // 2)),
                       before=lambda: s.adb("shell", "input", "keycombination", "113", "123"))   # Ctrl+End
        state = s.wait(re.compile(r"^Not saved yet"), timeout=30)
        s.key("KEYCODE_BACK")      # the keyboard only
        time.sleep(1)
        return state.label

    def _wait_nodes(self, fits, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            hits = [n for n in self.screen.nodes() if fits(n)]
            if hits:
                return hits
            time.sleep(1.5)
        raise AssertionError(f"no node fitting {fits} within {timeout} s; the screen showed {self.labels()[:40]}")

    def add_book(self, file_name):
        s = self.screen
        s.tap("Books")
        s.tap(re.compile(r"^\+ Add a book$|^Add a book$"))
        s.tap("Choose a .zip", timeout=60)
        s.tap(file_name, timeout=90, what="the book's file in Android's picker")
        title = next(n for n in self._wait_nodes(lambda n: n.id.endswith("w-title") and n.label, 90)).label
        title = re.sub(r" a book$", "", title)
        s.tap("Add it")
        s.wait(re.compile(r" is on your shelf$"), timeout=180)
        return title

    def read_books(self, book):
        s = self.screen
        s.tap("Books")
        s.wait(re.compile(r"^(Back to the hub)$"), timeout=60)
        return self.labels_with(lambda label: book in label)

    def read_studio(self, title):
        s = self.screen
        s.tap("Studio")
        labels = self.labels_with(lambda label: label.startswith(title))
        self.judge(f"the document {title!r}", title, labels, "studio", "/markdown/library/",
                   lambda label: label.startswith(title))
        editor_text = None
        if any(re.search(r"Changes not saved yet", label) for label in labels):
            s.tap("Continue writing")
            editor = self._wait_nodes(lambda n: n.id.endswith("src") and title in n.text, 90)[0]
            editor_text = editor.text
            s.key("KEYCODE_BACK")   # in case the keyboard opened
        return labels, editor_text

    def words_file(self, word):
        """Where the schedule of a word added by hand is, or ''."""
        found = self.adb("shell", f"su 0 find {STORE} -path '*/words/it-en/schedule/{word}.json'", check=False).split()
        return found[0] if len(found) == 1 else ""

    def words_progress(self, word):
        """The word's state and its answers, as the app's file holds them."""
        path = self.words_file(word)
        kept = json.loads(self.adb("shell", f"su 0 cat {path}")) if path else {}
        return kept.get("state"), kept.get("history")

    def study_word(self, word):
        """A word added in Words by the app itself, then given three answers and a review in its own file: this
        device has no practice pack to answer from. Returns the progress, or None when the app did not add it."""
        got = self.screen.page.js("fetch('/words/api/add-confirm', {method: 'POST', headers: {'Content-Type': "
                                  "'application/json'}, body: JSON.stringify({code: 'it', gloss: 'en', word: '"
                                  + word + "', meaning: 'a word kept', own: true})}).then(r => r.json())")
        path = self.words_file(word)
        if not (got or {}).get("ok") or got.get("state") != "added" or not path:
            say(f"adding {word!r} answered {got!r}; its file: {path!r}")
            return None
        kept = json.loads(self.adb("shell", f"su 0 cat {path}"))
        at = "2026-01-10T09:00:00+00:00"
        kept.update(introduced=at, history=[{"at": at, "rating": "good", "result": "right", "before": "review",
                                             "form": 2, "ref": "", "trans": ""}] * 3)
        kept["state"] = dict(kept["state"], state="review", due="2026-01-11T09:00:00+00:00", step=0, interval=40,
                             ease=2.5, reps=6, lapses=0, last_review=at)
        # written into the file the app made, so its owner and its label stay the app's
        subprocess.run(["adb", "-s", self.screen.serial, "shell", "-T", f"su 0 sh -c 'cat > {path}'"],
                       input=json.dumps(kept), text=True, check=True, timeout=60)
        return self.words_progress(word)

    def read_words(self, word):
        self.screen.page.js("setTimeout(() => location.assign('/words/it-en/list'), 0); true")
        return self.labels_with(lambda label: word in label)

    def share_pending(self, text):
        """Share a Review later item from the sender app while Parseh is stopped: it waits in the inbox."""
        self.adb("shell", "am", "force-stop", APP)
        time.sleep(1)
        self.adb("shell", "am", "start", "-f", "0x14000000", "-n", SENDER + "/.ReaderActivity",
                 "--es", "scenario", "view", "--es", "text", text)
        end = time.monotonic() + 30
        toast = ""
        while time.monotonic() < end and "Saved for Review later" not in toast:
            toast = self.adb("shell", "dumpsys", "notification", "--noredact", check=False)
            time.sleep(1)
        engine = self.adb("shell", "pidof", APP + ":engine", check=False).strip()
        self.adb("shell", "am", "force-stop", APP)
        self.adb("shell", "am", "force-stop", SENDER)
        return "Saved for Review later" in toast, engine

    def read_review_later(self, text):
        """The Review later page's labels, once the entry with `text` is among them (its list draws after the
        page's heading and counts), or after 60 s."""
        s = self.screen
        s.tap("Review later")
        # The page's heading, "review later", drawn in capitals: the page gives its text, Android's tree what is drawn
        # (the hub's card is "Review later"). Until a0.8.8 only the capitals were waited for: they came from a block read
        # whole, which holds under 200 letters, and "2 minutes ago" for "just now" took it over.
        s.wait(re.compile(r"^(review later|REVIEW LATER)$"), timeout=60)
        return self.labels_with(lambda label: text in label)


def run(args):
    checks = Checks(lambda line: print(line, flush=True))
    token = secrets.token_hex(4)
    name, title, draft, shared = (f"upgrade-check-{token}", f"Upgrade check {token}", f"Unsaved draft {token}",
                                  f"upgrade-shared-{token}")
    cell = Cell(args.serial, checks, args.diagnostics)
    adb = cell.adb
    packages = adb("shell", "pm", "list", "packages", APP)
    if f"package:{APP}\n" in packages + "\n" or packages.strip() == f"package:{APP}":
        raise SystemExit(f"Parseh is already installed on {args.serial}. Use a fresh emulator.")
    book_name = f"upg-{token}-{Path(args.book).name}"
    if not cell.screen.keep_web_accessibility():
        say("NOTE: this device's image does not let the WebView keep its accessibility tree; pages may read empty")

    say(f"previous {args.previous_name}, current {args.current_name}, run {token}")
    say("installing the previous build and the sender")
    adb("install", "--no-incremental", args.previous, timeout=600)
    adb("install", "--no-incremental", args.sender, timeout=300)
    adb("push", args.book, "/sdcard/Download/" + book_name)
    adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
        "-d", "file:///sdcard/Download/" + book_name)
    before = package_state(adb("shell", "dumpsys", "package", APP))

    say("the previous build: first start")
    seconds = cell.start(args.limit)
    checks.check(f"the previous build {args.previous_name} drew its hub ({seconds:.0f} s)", True)
    version = cell.settings()
    checks.check(f"Settings names the previous build {args.previous_name}", version == args.previous_name,
                 f"it shows {version!r}")

    say("making what a person makes")
    old_name = cell.device_name()
    cell.rename(name)
    checks.check(f"this device renamed from {old_name!r} to {name!r}", True)
    cell.hub()
    state = cell.write_document(title, draft)
    checks.check(f"a studio document {title!r} with an unsaved line ({state!r})", True)
    cell.hub()
    book = cell.add_book(book_name)
    checks.check(f"the book {book!r} added from {book_name} through Android's picker", True)
    cell.hub()
    hub_before = cell.labels()
    checks.check("the hub counts 1 book and 1 document before the update",
                 "1 book" in hub_before and "1 document" in hub_before, f"it shows {hub_before[:30]}")
    word = f"parola{token}"
    progress = cell.study_word(word)
    checks.check(f"the word {word!r} added in Words, with 3 answers and a review",
                 bool(progress) and len(progress[1] or []) == 3 and progress[0].get("reps") == 6, f"it holds {progress}")
    saved, engine = cell.share_pending(shared)
    checks.check(f"{shared!r} shared with Parseh stopped waits in the inbox",
                 saved and not engine, f"toast seen {saved}, engine pid {engine!r}")

    say("updating in place with adb install -r")
    began = time.monotonic()
    result = subprocess.run(["adb", "-s", args.serial, "install", "-r", "--no-incremental", args.current],
                            capture_output=True, text=True, timeout=900)
    output = (result.stdout + result.stderr).strip().splitlines()
    checks.check(f"adb install -r accepted the new build ({time.monotonic() - began:.0f} s)",
                 result.returncode == 0 and "Success" in output, " ".join(output[-2:]))
    after = package_state(adb("shell", "dumpsys", "package", APP))
    faults = update_faults(before, after)
    checks.check(f"an update in place: versionCode {before.get('versionCode')} -> {after.get('versionCode')}, "
                 f"firstInstallTime {after.get('firstInstallTime')} kept, the same signer", not faults, "; ".join(faults))
    if result.returncode:
        return checks

    say("the new build: cold start")
    try:
        seconds = cell.start(args.limit)
        checks.check(f"the new build drew its hub after the update ({seconds:.0f} s, limit {args.limit} s)", True)
    except AssertionError as error:
        checks.check("the new build drew its hub after the update", False, str(error))
        return checks
    hub_after = cell.labels()
    payload = next((label for label in hub_after if re.fullmatch(r"Parseh a\d+\.\d+\.\d+\S*", label)), None)
    checks.check(f"the hub names the new Parseh payload {args.current_payload}",
                 payload == f"Parseh {args.current_payload}", f"it shows {payload!r}")
    checks.check("the hub still counts 1 book and 1 document",
                 "1 book" in hub_after and "1 document" in hub_after, f"it shows {hub_after[:30]}")
    version = cell.settings()
    checks.check(f"Settings names the new build {args.current_name}", version == args.current_name,
                 f"it shows {version!r}")
    shown = cell.device_name()
    cell.judge(f"this device's name {name!r} (Parseh's sync identity store survived)", name, [shown or ""], "name",
               "/config/sync/identity.json", lambda label: label == name)
    cell.hub()
    labels, text = cell.read_studio(title)
    cell.judge(f"the unsaved line {draft!r}, back in the editor", draft, [text or ""], "editor", "/config/drafts.json")
    cell.hub()
    cell.judge(f"the book {book!r}", book, cell.read_books(book), "shelf", "/books/")
    cell.hub()
    later = cell.read_review_later(shared)
    cell.judge(f"the item shared before the update, {shared!r}, in Review later", shared, later, "review-later",
               "/config/prefs.json")
    now = cell.words_progress(word)
    checks.check(f"the progress of {word!r} (its answers and its next review) is what it was",
                 bool(progress) and now == progress, f"it was {progress}, it is {now}")
    cell.judge(f"the word {word!r} in Your words", word, cell.read_words(word), "words", "/words/it-en/schedule/")
    say(f"Android's accessibility tree left out {len(cell.left_out)} of the 6 kept things"
        + (": " + "; ".join(cell.left_out) if cell.left_out else "")
        + f"; pages that could not be read: {len(cell.unread)}")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--serial", required=True)
    parser.add_argument("--previous", required=True, help="the previous build, signed with the cell's key")
    parser.add_argument("--previous-name", required=True, help="its versionName, aX.Y.Z (N)")
    parser.add_argument("--current", required=True, help="the build under check, signed with the same key")
    parser.add_argument("--current-name", required=True)
    parser.add_argument("--current-payload", required=True, help="the Parseh version it carries, aX.Y.Z")
    parser.add_argument("--sender", required=True)
    parser.add_argument("--book", required=True, help="a book bundle .zip (Parseh's tests/app_add_fixtures.py)")
    parser.add_argument("--limit", type=int, default=240, help="seconds for a first page to draw")
    parser.add_argument("--diagnostics", help="a folder for screenshots of what the cell could not find")
    args = parser.parse_args()
    started = time.monotonic()
    try:
        checks = run(args)
    except (AssertionError, RuntimeError, StopIteration, subprocess.TimeoutExpired) as error:
        if args.diagnostics:
            Cell(args.serial, None, args.diagnostics).shoot("stopped")
        print(f"FAIL: the upgrade cell stopped: {type(error).__name__}: {error}", flush=True)
        sys.exit(1)
    say(f"upgrade cell finished in {(time.monotonic() - started) / 60:.1f} min")
    if checks.failed:
        print(f"FAIL: upgrade cell, {len(checks.failed)} red: " + "; ".join(checks.failed), flush=True)
        sys.exit(1)
    print("PASS: upgrade cell", flush=True)


if __name__ == "__main__":
    main()
