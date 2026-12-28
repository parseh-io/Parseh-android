# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive an app as a person does, through Android's accessibility tree only: no DevTools, no run-as.

The production build is not debuggable, so a check of it can read only what Android shows: the labels of the
WebView's nodes (uiautomator) and the system's own dialogs. Every control is found by its label, scrolled to when it
is off the screen, and tapped at its centre with `input tap`.
"""
import re
import subprocess
import time
import xml.etree.ElementTree as ET

BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
# Under a loaded host Android may say an app is not responding; a person waits, and so does the check.
NOT_RESPONDING = ("isn't responding", "is not responding")


class Node:
    def __init__(self, element):
        self.element = element
        self.text = element.get("text") or ""
        self.desc = element.get("content-desc") or ""
        self.label = self.text or self.desc
        self.cls = element.get("class") or ""
        self.package = element.get("package") or ""
        self.id = element.get("resource-id") or ""
        self.clickable = element.get("clickable") == "true"
        self.enabled = element.get("enabled") == "true"
        x1, y1, x2, y2 = map(int, BOUNDS.match(element.get("bounds") or "[0,0][0,0]").groups())
        self.box = (x1, y1, x2, y2)

    covered = False      # a page's own node: something else lies over its middle

    @classmethod
    def of_page(cls, row, origin, scale):
        """A node from the page itself (webpage.py), at its place on the screen."""
        node = cls(ET.Element("node", {
            "text": row["text"], "content-desc": row["desc"], "class": "page." + row["cls"], "resource-id": row["id"],
            "clickable": str(row["control"]).lower(), "enabled": str(row["enabled"]).lower(),
            "bounds": "[%d,%d][%d,%d]" % tuple(round(v * scale) + origin[i % 2] for i, v in enumerate(row["box"]))}))
        node.covered = row["covered"]
        node.own = row["own"]
        return node

    @property
    def shown(self):
        x1, y1, x2, y2 = self.box
        return x2 - x1 > 4 and y2 - y1 > 4

    @property
    def centre(self):
        x1, y1, x2, y2 = self.box
        return (x1 + x2) // 2, (y1 + y2) // 2

    def __repr__(self):
        return f"{self.cls.rsplit('.', 1)[-1]}({self.label!r})"


# A WebView page whose tree holds no more than its app bar's few labels for this long is reopened (see bare()).
BARE_SECONDS = 25


class Screen:
    def __init__(self, serial, log=print, reopen=None, page=None):
        self.serial = serial
        # A webpage.WebPage: Parseh's own pages are then read from the page, all else from Android's tree.
        self.page = page
        self.origin = None
        self.log = log
        # Called when a page's accessibility tree stays bare: the cell closes and reopens the app, which comes back
        # on the same page, freshly loaded. Each use is a NOTE line.
        self.reopen = reopen
        self.reopened = 0

    def bare(self, nodes, since):
        """Reopen the app when the WebView's tree has stayed bare (its root and app bar only) for
        BARE_SECONDS: under load the WebView of builds 10 and 11 sometimes gave a page no other node, though the
        page was drawn (24 December 2026). Returns the new `since`."""
        if any(n.cls.startswith("page.") for n in nodes):
            return None                         # read from the page itself: whole by its nature
        labelled = [n for n in nodes if n.label]
        views = [n for n in nodes if n.cls.endswith("WebView")]
        if not views:
            return None
        # Bare: nothing labelled below the app bar (its links, title and More end an eighth of the way down).
        top, bottom = views[0].box[1], views[0].box[3]
        below = top + (bottom - top) // 8
        content = [n for n in labelled if n.shown and n.box[1] >= below and not n.cls.endswith("WebView")]
        # One lone line of text is no page either: "Add a document" was drawn whole and its tree stopped at its
        # first line (27 December 2026, build 11).
        if len(content) > 1 or any(n.clickable or n.cls.endswith("Button") for n in content):
            return None
        since = since or time.monotonic()
        if self.reopen and time.monotonic() - since > BARE_SECONDS:
            self.reopened += 1
            self.log(f"NOTE: the page's accessibility tree stayed bare ({[n.label for n in labelled]}) for "
                     f"{BARE_SECONDS} s; the app is closed and reopened on the same page")
            self.reopen()
            return None
        return since

    def keep_web_accessibility(self):
        """Ask the WebView to keep its accessibility tree, for a device whose image allows it (ro.debuggable=1).

        uiautomator turns accessibility on for each dump only; the WebView then builds its tree too late for that
        dump, and a page brought back by Back kept its app bar only (24 December 2026, builds 10 and 11). This
        changes the test device's WebView, not the app: the file is read when a WebView process starts.
        """
        if self.adb("shell", "getprop", "ro.debuggable").strip() != "1":
            return False
        self.adb("shell", "echo '_ --force-renderer-accessibility' > /data/local/tmp/webview-command-line")
        return True

    def adb(self, *args, check=True, timeout=120):
        done = subprocess.run(["adb", "-s", self.serial, *args], capture_output=True, text=True, timeout=timeout)
        if check and done.returncode:
            raise RuntimeError(f"adb {' '.join(args)}: {done.stderr.strip() or done.stdout.strip()}")
        return done.stdout

    def nodes(self):
        """What is on the screen: the page's own nodes while Parseh's page is in front and can be asked, else
        Android's accessibility tree."""
        read = self.page.read() if self.page else None
        if read is None:
            return self.tree()
        if self.origin is None:
            view = next((n for n in self.tree() if n.cls.endswith("WebView")), None)
            if view is None:
                return self.tree()
            self.origin = view.box[:2]
        nodes = [Node.of_page(row, self.origin, read["scale"]) for row in read["nodes"]]
        return sorted(nodes, key=lambda n: not n.own)     # a block read whole comes after the elements of its own text

    def tree(self):
        xml = self.adb("shell", "uiautomator dump /data/local/tmp/screen.xml >/dev/null 2>&1; "
                       "cat /data/local/tmp/screen.xml", check=False)
        start = xml.find("<?xml")
        if start < 0:
            return []
        try:
            root = ET.fromstring(xml[start:])
        except ET.ParseError:
            return []
        found = [Node(element) for element in root.iter("node")]
        if any(any(words in node.text for words in NOT_RESPONDING) for node in found):
            wait = next((node for node in found if node.text == "Wait" and node.clickable), None)
            if wait:
                self.log("NOTE: Android said an app was not responding; the check tapped Wait, as a person would.")
                self.tap_at(*wait.centre)
                time.sleep(2)
                return []
        return found

    def tap_at(self, x, y):
        self.adb("shell", "input", "tap", str(x), str(y))

    def find(self, match, nodes=None):
        """The nodes whose label matches: a string is a whole label or its first line, a regex is searched."""
        nodes = self.nodes() if nodes is None else nodes
        def fits(node):
            for label in (node.text, node.desc):
                if not label:
                    continue
                if isinstance(match, str):
                    if label == match or label.split("\n")[0] == match:
                        return True
                    # A card's label is its heading and then its lines ("Studio Documents you read and write ..."):
                    # a dump may hold the card without its heading's own text node.
                    if node.clickable and label.replace("\n", " ").startswith(match + " "):
                        return True
                elif match.search(label):
                    return True
            return False
        return [node for node in nodes if fits(node)]

    def wait(self, match, timeout=60, shown=True, what=None):
        """The first matching node, once it is there (and on the screen, unless shown=False)."""
        end = time.monotonic() + timeout
        nodes = []
        bare = None
        while True:
            nodes = self.nodes()
            hits = [n for n in self.find(match, nodes) if n.shown or not shown]
            if hits:
                return hits[0]
            bare = self.bare(nodes, bare)
            if time.monotonic() > end:
                labels = [n.label for n in nodes if n.label][:40]
                raise AssertionError(f"{what or match!r} did not appear within {timeout} s; the screen showed {labels}")
            time.sleep(1.5)

    def tap(self, match, timeout=60, what=None, scroll=True):
        """Tap the control with that label, scrolling down (then up) to bring it onto the screen."""
        end = time.monotonic() + timeout
        direction = 1
        swipes = 0
        bare = None
        still = None
        while True:
            nodes = self.nodes()
            hits = self.find(match, nodes)
            if not hits:
                bare = self.bare(nodes, bare)
            # A label's text node is often inside the clickable card that holds it: tap the card's centre if the
            # text itself is not clickable, so the tap lands on the control.
            # What lies under the app bar is in the window and still cannot be tapped: it is scrolled to like the rest.
            shown = [n for n in hits if n.shown and not n.covered]
            if shown:
                if isinstance(match, str):      # "Settings" before "Settings of this page"
                    shown.sort(key=lambda n: match not in (n.text, n.desc, n.text.split("\n")[0]))
                pick = next((n for n in shown if n.clickable and n.enabled), shown[0])
                if pick.cls.startswith("page.") and pick.centre != still:
                    still = pick.centre         # a sheet or a scroll may still be moving it: tapped once it stands
                    time.sleep(0.4)
                    continue
                self.tap_at(*pick.centre)
                return pick
            if time.monotonic() > end:
                labels = [n.label for n in nodes if n.label][:40]
                raise AssertionError(f"cannot find {what or match!r} to tap within {timeout} s; the screen showed {labels}")
            if scroll and hits:
                # It is in the page but off the screen: move the page by half a screen towards it.
                if hits[0].cls.startswith("page."):     # its box is cut to the window: at the top edge, or at the bottom
                    direction = 1 if hits[0].centre[1] > self.height() // 2 else -1
                self.swipe(direction)
                swipes += 1
                if swipes == 8:
                    direction = -direction
                time.sleep(1)
            else:
                time.sleep(1.5)

    def height(self):
        return int(self.adb("shell", "wm", "size").split()[-1].split("x")[1])

    def swipe(self, direction):
        size = self.adb("shell", "wm", "size").split()[-1]
        width, height = map(int, size.split("x"))
        x, low, high = width // 2, height * 3 // 4, height // 4
        start, finish = (low, high) if direction > 0 else (high, low)
        self.adb("shell", "input", "swipe", str(x), str(start), str(x), str(finish), "400")

    def text(self, value):
        """Type text as the keyboard does (input text needs %s for a space)."""
        self.adb("shell", "input", "text", value.replace(" ", "%s"))

    def key(self, *codes):
        for code in codes:
            self.adb("shell", "input", "keyevent", str(code))

    def select_all(self):
        self.adb("shell", "input", "keycombination", "113", "29")  # Ctrl+A

    def focus(self):
        out = self.adb("shell", "dumpsys", "window", "displays", check=False)
        return next((line.strip() for line in out.splitlines() if "mCurrentFocus=" in line), "")
