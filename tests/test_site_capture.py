# SPDX-License-Identifier: GPL-3.0-or-later
"""The site view's capture (app/src/main/assets/site_capture.js) on stand-in pages of an online dictionary.

The pages in tests/fixtures/site/ have the structure of the pages the owner saved from the site and invented words.
No request goes to the site. The script runs in a headless Chromium already on this machine (Playwright's headless
shell, or PARSEH_HEADLESS_SHELL), never one this test installs; without one the test is skipped and says so.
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
WORK = Path(os.environ.get("PARSEH_TEST_TMP", Path.home() / ".cache/parseh-a087-android"))


def headless_shell():
    named = os.environ.get("PARSEH_HEADLESS_SHELL")
    if named:
        return named if os.access(named, os.X_OK) else None
    for found in sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/*/chrome-headless-shell")):
        if os.access(found, os.X_OK):
            return str(found)
    return None


SHELL = headless_shell()


def capture(page):
    """What the script answers on PAGE once it has loaded, as the app reads it."""
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="site-capture-") as tmp:
        html = (PAGES / page).read_text(encoding="utf-8")
        probe = ("<script>addEventListener('load', () => setTimeout(() => {"
                 "const out = document.createElement('pre'); out.id = 'parseh-capture';"
                 "out.textContent = eval(%s); document.documentElement.appendChild(out); }, 50));</script>"
                 % json.dumps(SCRIPT.read_text(encoding="utf-8")))
        target = Path(tmp) / page
        target.write_text(html.replace("</body>", probe + "</body>"), encoding="utf-8")
        done = subprocess.run([SHELL, "--headless", "--disable-gpu", "--no-first-run",
                               "--user-data-dir=" + str(Path(tmp) / "profile"), "--virtual-time-budget=3000",
                               "--dump-dom", target.as_uri()],
                              capture_output=True, text=True, timeout=60)
        found = re.search(r'<pre id="parseh-capture">(.*?)</pre>', done.stdout, re.S)
        if not found:
            raise AssertionError("no answer from the page: " + done.stderr[-2000:])
        import html as htmllib
        return json.loads(htmllib.unescape(found.group(1)))


@unittest.skipUnless(SHELL, "no headless Chromium on this machine (set PARSEH_HEADLESS_SHELL)")
class SiteCapture(unittest.TestCase):
    def test_an_entry_is_the_words_container(self):
        got = capture("entry.html")
        self.assertEqual(got["state"], "entry")
        self.assertIn("Definition of نمونک", got["heading"])
        self.assertTrue(got["html"].startswith('<div class="row row-gutter words-container">'))
        self.assertEqual(got["html"].count('class="word-wrapper"'), 2)
        self.assertIn("چیزی ساختگی برای آزمودن", got["html"])

    def test_only_the_main_content(self):
        got = capture("entry.html")
        self.assertNotIn("dictionaries-nav", got["html"])
        self.assertNotIn("About", got["html"])
        self.assertNotIn("<script", got["html"], "the site's scripts are not handed on")

    def test_no_results_found(self):
        got = capture("absent.html")
        self.assertEqual(got["state"], "absent")
        self.assertIn("No results found.", got["html"])

    def test_the_check_and_an_empty_list_are_not_yet(self):
        self.assertEqual(capture("check.html"), {"state": "wait"})
        self.assertEqual(capture("loading.html"), {"state": "wait"})


if __name__ == "__main__":
    unittest.main()
