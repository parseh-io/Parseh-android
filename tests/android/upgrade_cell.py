# SPDX-License-Identifier: GPL-3.0-or-later
"""The upgrade cell: the previous published build, updated in place by the build under check, keeps what a person
made with it.

On a fresh emulator, with both APKs signed by one throwaway key, the cell installs the previous build and, through
Android's accessibility tree only (the production build has no DevTools and no run-as), as a person would:
  renames this device in Settings, to a name made for this run;
  writes a studio document and types a line into it without saving it (a draft);
  adds a book from a .zip through Android's file picker;
  shares a Review later item from another app while Parseh is stopped (it waits in the inbox).
It then updates the app with `adb install -r` and checks, from what Android and the pages show, that the first
install time is unchanged and the version code raised, that the new build's hub draws, that Settings names the new
build, and that the name, the document, its draft, the book and the shared item are all there.

Each check prints one PASS or FAIL line. The cell is red when any check failed.
"""
import argparse
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

APP = "io.parseh.app"
SENDER = "org.example.parsehsender"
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


# ---- the cell -----------------------------------------------------------------------------------------------------

def say(message):
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} {message}", flush=True)


class Cell:
    def __init__(self, serial, checks, diagnostics=None):
        from screen import Screen
        self.screen = Screen(serial, log=say, reopen=self.reopen)
        self.checks = checks
        self.diagnostics = Path(diagnostics) if diagnostics else None

    def adb(self, *args, **kwargs):
        return self.screen.adb(*args, **kwargs)

    def labels(self):
        return [node.label for node in self.screen.nodes() if node.label]

    def hub(self):
        """Go to the hub by the page's own link. If its cards do not come into the accessibility tree (a WebView
        under load sometimes gives the app bar only), reload the hub by its title, and failing that reopen the app,
        as a person would; each recovery is a NOTE line in the log, with a screenshot."""
        s = self.screen
        s.tap(re.compile(r"^(Home: the hub|Parseh, the hub|Back to the hub)$"), what="the way to the hub")
        for recovery in ("reload", "reopen", None):
            try:
                s.wait("Books", timeout=45)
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

    def rename(self, name):
        s = self.screen
        s.tap("Rename")
        s.wait("This device’s name", timeout=90)
        field = next(n for n in s.nodes() if n.cls.endswith("EditText"))
        s.tap_at(*field.centre)
        s.select_all()
        s.text(name)
        time.sleep(1)
        buttons = [n for n in s.find("Rename") if n.clickable]
        s.tap_at(*buttons[-1].centre)   # the sheet's Rename, below the card's
        s.wait(name, timeout=90)

    def write_document(self, title, draft):
        s = self.screen
        s.tap("Studio")
        s.tap(re.compile(r"^\+ Add a document$|^Add a document$"))
        # The way to add is a list of radio buttons; the first touch also draws the page's accessibility tree.
        s.tap(re.compile(r"Write it yourself"), timeout=90)
        field = self._wait_nodes(lambda n: n.id.endswith("w-title"))[0]
        s.tap_at(*field.centre)
        s.text(title)
        time.sleep(1)
        s.tap("Write it")
        editor = next(n for n in self._wait_nodes(lambda n: n.id.endswith("src") and title in n.text, 90))
        # Into the text itself: the editor's lower part sits under the insert bar (Undo, Note, ...).
        x1, y1, x2, y2 = editor.box
        s.tap_at((x1 + x2) // 2, min(y1 + 150, (y1 + y2) // 2))
        s.adb("shell", "input", "keycombination", "113", "123")   # Ctrl+End: after the text's last line
        s.text(draft)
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

    def read_books(self):
        s = self.screen
        s.tap("Books")
        s.wait(re.compile(r"^(Back to the hub)$"), timeout=60)
        time.sleep(2)
        labels = self.labels()
        s.tap(re.compile(r"^\+ Add a book$|^Add a book$"))
        s.wait("Home: the hub", timeout=60)
        return labels

    def read_studio(self, title):
        s = self.screen
        s.tap("Studio")
        s.wait(re.compile("^" + re.escape(title)), timeout=60)
        time.sleep(2)
        labels = self.labels()
        editor_text = None
        if any(re.search(r"Changes not saved yet", label) for label in labels):
            s.tap("Continue writing")
            editor = self._wait_nodes(lambda n: n.id.endswith("src") and title in n.text, 90)[0]
            editor_text = editor.text
            s.key("KEYCODE_BACK")   # in case the keyboard opened
        return labels, editor_text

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
        s.wait("REVIEW LATER", timeout=60)
        try:
            s.wait(text, timeout=60, shown=False)
        except AssertionError:
            pass
        return self.labels()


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
    checks.check(f"this device is still called {name!r} (Parseh's sync identity store survived)", shown == name,
                 f"it shows {shown!r}")
    cell.hub()
    labels, text = cell.read_studio(title)
    checks.check(f"the studio still lists {title!r}", any(label.startswith(title) for label in labels),
                 f"it shows {labels[:20]}")
    checks.check(f"the unsaved line {draft!r} is back in the editor", bool(text) and draft in text,
                 f"the studio showed {labels[:6]}, the editor {text!r}")
    cell.hub()
    books = cell.read_books()
    checks.check(f"the shelf still holds {book!r}", any(book in label for label in books), f"it shows {books[:20]}")
    cell.hub()
    later = cell.read_review_later(shared)
    checks.check(f"the item shared before the update, {shared!r}, is in Review later", shared in later,
                 f"it shows {later[:20]}")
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
