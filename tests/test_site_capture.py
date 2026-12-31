# SPDX-License-Identifier: GPL-3.0-or-later
"""The site view's capture (app/src/main/assets/site_capture.js) on stand-in pages of an online dictionary.

The pages in tests/fixtures/site/ have the structure of the pages the owner saved from the site and invented words.
No request goes to the site. The script runs in a headless Chromium already on this machine (PARSEH_HEADLESS_SHELL,
the one Parseh's tests/laystore.py laid in PARSEH_TEST_STORE, or Playwright's), never one this test installs; without one the test is skipped and says so.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPT = ROOT / "app/src/main/assets/site_capture.js"
PAGES = HERE / "fixtures/site"
WORK = Path(os.environ.get("PARSEH_TEST_TMP", ROOT / "build/site-capture"))


def headless_shell():
    named = os.environ.get("PARSEH_HEADLESS_SHELL")
    if named:
        return named if os.access(named, os.X_OK) else None
    laid = os.environ.get("PARSEH_TEST_STORE")
    for found in [*(sorted(Path(laid).glob("chromium/chrome-*/chrome")) if laid else []),
                  *sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/*/chrome-headless-shell"))]:
        if os.access(found, os.X_OK):
            return str(found)
    return None


SHELL = headless_shell()


def capture(page, html=None):
    """What the script answers on PAGE (or the text HTML, named PAGE) once it has loaded, as the app reads it."""
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="site-capture-") as tmp:
        html = html if html is not None else (PAGES / page).read_text(encoding="utf-8")
        probe = ("<script>addEventListener('load', () => setTimeout(() => {"
                 "const out = document.createElement('pre'); out.id = 'parseh-capture';"
                 "out.textContent = eval(%s); document.documentElement.appendChild(out); }, 50));</script>"
                 % json.dumps(SCRIPT.read_text(encoding="utf-8")))
        target = Path(tmp) / page
        target.write_text(html.replace("</body>", probe + "</body>"), encoding="utf-8")
        # Chrome for Testing starts with trial features on, and with them its --dump-dom never ends
        done = subprocess.run([SHELL, "--headless", "--disable-gpu", "--no-first-run",
                               "--disable-field-trial-config", "--disable-background-networking",
                               "--user-data-dir=" + str(Path(tmp) / "profile"), "--virtual-time-budget=3000",
                               "--dump-dom", target.as_uri()],
                              capture_output=True, text=True, timeout=180)   # a loaded machine is slow to start it
        found = re.search(r'<pre id="parseh-capture">(.*?)</pre>', done.stdout, re.S)
        if not found:
            raise AssertionError("no answer from the page: " + done.stderr[-2000:])
        import html as htmllib
        return json.loads(htmllib.unescape(found.group(1)))


@unittest.skipUnless(SHELL, "no headless Chromium on this machine (set PARSEH_HEADLESS_SHELL)")
class SiteCapture(unittest.TestCase):
    """The one shape agreed for the Parseh link extension and the app: each block's fields as text, unsplit."""

    def test_an_entry_is_its_blocks(self):
        got = capture("entry.html")
        self.assertEqual(got["state"], "entry")
        content = got["content"]
        self.assertEqual(content["summary"], {"shown": 2, "total": 2})
        first, second = content["blocks"]
        self.assertEqual(first, {"key": "1001", "dictionary": "لغت‌نامه آزمون", "headword": "نمونک",
                                 "pron": "[ نَ مو نَ ]", "source": "لغت‌نامه آزمون", "pos": "اسم",
                                 "body": "[ نَ مو نَ ] (اِ) چیزی ساختگی برای آزمودن. || نوشته‌ای که هیچ‌جا نیست. (فرهنگ آزمون)."})
        self.assertEqual(second["key"], "1002")
        self.assertEqual(second["pron"], "")
        self.assertEqual(second["pos"], "")

    def test_the_long_text_before_the_short_one_and_unsplit(self):
        body = capture("entry.html")["content"]["blocks"][1]["body"]
        self.assertEqual(body, "نام جایی ساختگی در کتابی که نیست. || نام رودی ساختگی. (فرهنگ آزمون).")

    def test_text_only_and_nothing_of_the_site_around_it(self):
        raw = json.dumps(capture("entry.html"), ensure_ascii=False)
        for left_out in ("<", "window.inEntry", "About", "All", "Showing"):
            self.assertNotIn(left_out, raw)
        # "count", the entries on the page, is the script's word to the app (SitePolicy makes `truncated` of it)
        self.assertEqual(set(capture("entry.html")), {"state", "content", "count"})

    def test_a_page_of_many_entries_sends_the_first_hundred_and_says_how_many(self):
        page = (PAGES / "entry.html").read_text(encoding="utf-8")
        one = page[page.index('<div data-key="1002">'):page.index("</div>  </div>\n</section>")]
        many = "".join(one.replace('data-key="1002"', 'data-key="%d"' % (2000 + i)) for i in range(120))
        got = capture("many.html", page.replace(one, many))
        self.assertEqual(got["count"], 121)
        self.assertEqual(len(got["content"]["blocks"]), 100)
        self.assertEqual(got["content"]["blocks"][0]["key"], "1001")

    def test_no_results_found(self):
        self.assertEqual(capture("absent.html"), {"state": "absent", "content": None})

    def test_the_check_and_an_empty_list_are_not_yet(self):
        self.assertEqual(capture("check.html"), {"state": "wait"})
        # the list's container is there: from now on a tap in the view does nothing (SitePolicy)
        self.assertEqual(capture("loading.html"), {"state": "wait", "list": True})


if __name__ == "__main__":
    unittest.main()
