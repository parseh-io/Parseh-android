# SPDX-License-Identifier: GPL-3.0-or-later
"""The site view's limits that live in its source, not in SitePolicy's logic (SitePolicyTest holds that).

- The view gives the site's page no bridge: nothing of the site's scripts can call the app. The one script the app
  runs there is its own capture.
- The capture goes only back to the Parseh page that asked: no network call, intent or broadcast from the view.
- The view's WebView takes its limits from SitePolicy's constants.
- The stand-in for the site exists in the debug build only. The release and provisional builds' SiteFixture holds none,
  and tools/release_fixture_check.py finds none of it in a built APK.
"""
import importlib.util
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app/src"
VIEW = (APP / "main/java/io/parseh/app/SiteActivity.java").read_text(encoding="utf-8")


def code(text):
    """The Java without its comments and string literals' contents, so a word in a comment proves nothing."""
    # one pass, so that a // inside a string is not taken for a comment
    token = re.compile(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*', re.S)
    return token.sub(lambda m: '""' if m.group(0).startswith('"') else "", text)


class TheBarFollowsParsehsColours(unittest.TestCase):
    """The view opened with white system icons on a cream bar: it took the device's night setting, not Parseh's theme."""

    def test_the_page_colour_goes_to_the_view_and_its_bars(self):
        main = (APP / "main/java/io/parseh/app/MainActivity.java").read_text(encoding="utf-8")
        self.assertIn('putExtra(SiteActivity.EXTRA_COLOR, getPreferences(MODE_PRIVATE).getInt("pageColor", SEPIA))', main)
        body = code(VIEW)
        self.assertIn("getIntExtra(EXTRA_COLOR, SEPIA)", body)
        self.assertIn("SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR", body)
        self.assertIn("boolean light = Color.luminance(color) >= 0.18;", body)
        self.assertIn("boolean light = Color.luminance(rgb) >= 0.18;", main)   # the same line as the pages' own
        self.assertEqual(body.count("setTextColor(ink)"), 3)   # the name, the close button, the give-up line


class TheViewHasNoBridge(unittest.TestCase):
    def test_nothing_of_the_app_is_given_to_the_page(self):
        body = code(VIEW)
        for name in ("addJavascriptInterface", "addWebMessageListener", "addDocumentStartJavaScript",
                     "postWebMessage", "createWebMessageChannel", "WebViewCompat", "AndroidBridge", "ParsehApp",
                     "JavaScriptReplyProxy", "WebMessage"):
            self.assertNotIn(name, body)

    def test_the_one_script_run_there_is_the_apps_capture(self):
        body = code(VIEW)
        self.assertEqual(body.count("evaluateJavascript("), 1)
        self.assertIn("evaluateJavascript(script,", body)
        self.assertIn('asset("")', body)   # the string is the asset's name, stripped above
        self.assertIn('asset("site_capture.js")', VIEW)
        self.assertNotIn("loadUrl(\"javascript", VIEW)

    def test_the_capture_goes_only_back_to_the_page_that_asked(self):
        body = code(VIEW)
        for name in ("HttpURLConnection", "openConnection", "Socket", "startActivity", "sendBroadcast",
                     "ACTION_VIEW", "ACTION_SEND", "ClipboardManager", "FileOutputStream", "getSharedPreferences"):
            self.assertNotIn(name, body)
        self.assertEqual(re.findall(r"setResult\(RESULT_OK[^;]*;", body),
                         ['setResult(RESULT_OK, new Intent().putExtra(EXTRA_ANSWER, answer.toString()));'])
        # the page's side: the answer is the bridge's reply, on the port of the page on the device's own server
        main = (APP / "main/java/io/parseh/app/MainActivity.java").read_text(encoding="utf-8")
        bridge = (APP / "main/java/io/parseh/app/AndroidBridge.java").read_text(encoding="utf-8")
        self.assertIn("getStringExtra(SiteActivity.EXTRA_ANSWER)", main)
        self.assertIn('activity.lookUpSite(args.optString("source"), args.optString("word"), reply::done)', bridge)
        self.assertIn('addWebMessageListener(web, "ParsehHost", Collections.singleton(origin)', bridge)

    def test_the_webview_takes_its_limits_from_the_policy(self):
        for line in ("setAllowFileAccess(SitePolicy.FILE_ACCESS)", "setAllowContentAccess(SitePolicy.CONTENT_ACCESS)",
                     "setSupportMultipleWindows(SitePolicy.MULTIPLE_WINDOWS)",
                     "setJavaScriptCanOpenWindowsAutomatically(SitePolicy.OPEN_WINDOWS)",
                     "setGeolocationEnabled(SitePolicy.GEOLOCATION)", "return SitePolicy.FILE_CHOOSER;",
                     "return SitePolicy.NEW_WINDOW;", "request.deny()", "MIXED_CONTENT_NEVER_ALLOW",
                     "setDownloadListener((url, agent, disposition, mime, length) -> { })",
                     "policy.navigation(request.getUrl().toString(), request.isForMainFrame(),",
                     "request.isForMainFrame() ? p.mainRequest(url) : p.subresource(url)"):
            self.assertIn(line, VIEW)

    def test_its_own_process_and_not_exported(self):
        manifest = (APP / "main/AndroidManifest.xml").read_text(encoding="utf-8")
        entry = re.search(r'<activity android:name="\.SiteActivity"[^>]*>', manifest, re.S).group(0)
        self.assertIn('android:exported="false"', entry)
        self.assertIn('android:process=":site"', entry)
        app = (APP / "main/java/io/parseh/app/ParsehApplication.java").read_text(encoding="utf-8")
        self.assertIn('setDataDirectorySuffix("site")', app)


class TheStandInIsDebugOnly(unittest.TestCase):
    def test_a_release_and_a_provisional_build_have_none(self):
        for variant in ("release", "provisional"):
            fixture = (APP / variant / "java/io/parseh/app/SiteFixture.java").read_text(encoding="utf-8")
            body = code(fixture)
            self.assertRegex(body, r"static String\[\] origins\(android\.content\.Context context\) throws "
                                   r"java\.io\.IOException \{ return null; \}")
            for name in ("http", "127", "File", "URL", "Connection", "CANARY", "json", "JSON", "read"):
                self.assertNotIn(name, body, variant)

    def test_the_main_code_names_no_stand_in(self):
        for path in (APP / "main").rglob("*"):
            if path.is_file() and path.suffix in (".java", ".js", ".xml"):
                text = path.read_text(encoding="utf-8")
                for name in ("__parseh_site_fixture", "site-fixture.json", "127.0.0.1:"):
                    self.assertNotIn(name, text, path)

    def test_the_debug_stand_in_fails_closed(self):
        debug = code((APP / "debug/java/io/parseh/app/SiteFixture.java").read_text(encoding="utf-8"))
        # no file: no stand-in; a file: the canary must answer exactly, else nothing is loaded
        self.assertIn("if (!file.isFile()) return null;", debug)
        self.assertIn("c.getResponseCode() != 200 || !token.equals(", debug)
        self.assertEqual(debug.count("return new String[] {origin, widget};"), 1)
        # the widget's origin is a loopback port as strict as the stand-in's own, or none
        raw = (APP / "debug/java/io/parseh/app/SiteFixture.java").read_text(encoding="utf-8")
        self.assertIn('widget != null && !widget.matches("http://127\\\\.0\\\\.0\\\\.1:[0-9]{4,5}")', raw)
        view = code(VIEW)
        self.assertIn("catch (IOException e) {", view)
        self.assertIn("runOnUiThread(() -> answer(unreadable()));", view)


def load_checker():
    spec = importlib.util.spec_from_file_location("release_fixture_check", ROOT / "tools/release_fixture_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheBuiltApkHasNone(unittest.TestCase):
    def apk(self, folder, dex):
        path = Path(folder) / "app.apk"
        with zipfile.ZipFile(path, "w") as z:
            for name, data in dex.items():
                z.writestr(name, data)
        return path

    def test_a_release_apk_without_the_stand_in_passes(self):
        check = load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            apk = self.apk(tmp, {"classes.dex": b"dex\n035\0 io/parseh/app/SiteFixture origin",
                                 "classes2.dex": b"dex\n035\0 other"})
            self.assertEqual(check.found(apk), [])

    def test_a_stand_in_in_any_dex_fails(self):
        check = load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            apk = self.apk(tmp, {"classes.dex": b"dex\n035\0 clean",
                                 "classes3.dex": b"dex\n035\0 /__parseh_site_fixture x"})
            self.assertEqual(check.found(apk), [("classes3.dex", "/__parseh_site_fixture")])
            self.assertNotEqual(check.main([str(apk)]), 0)

    def test_no_dex_at_all_fails(self):
        check = load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            apk = self.apk(tmp, {"AndroidManifest.xml": b"x"})
            self.assertNotEqual(check.main([str(apk)]), 0)


class TheReleaseCheckRunsIt(unittest.TestCase):
    """The one release command runs the site suite as "site-view" (tests-android's listing: acceptance.py's --only,
    tools/release_scope.py, tests/android/expected-passes.json), and the suite keeps its own two port forwards."""

    def test_acceptance_dispatches_site_view(self):
        text = (ROOT / "tests/android/acceptance.py").read_text()
        self.assertRegex(text, r'"site-view"')
        self.assertRegex(text, r'args\.only == "site-view":\s*\n\s*from site_view_device import check')

    def test_the_suite_opens_and_removes_its_own_reverse_ports(self):
        text = (ROOT / "tests/android/site_view_device.py").read_text()
        check = text[text.index("def check("):text.index("\ndef run(")]
        self.assertIn("for forward in (port, leak_port, widget_port):", check)
        self.assertIn('target.adb("reverse", "--no-rebind", f"tcp:{forward}", f"tcp:{forward}")', check)
        self.assertIn('stack.callback(target.adb, "reverse", "--remove", f"tcp:{forward}", check=False)', check)

    def test_it_is_a_default_suite_held_to_its_thirteen_passes(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            import release_scope
        finally:
            sys.path.pop(0)
        self.assertIn("site-view", release_scope.DEFAULT_SUITES)
        import json
        self.assertEqual(json.loads((ROOT / "tests/android/expected-passes.json").read_text())["site-view"], 13)


class TheRulingsOf26December(unittest.TestCase):
    """The coordinator's R2, R4 and R5 where they live in the source (SitePolicyTest holds R1, R3 and the rules)."""

    def test_third_party_cookies_on_in_the_view_and_never_in_parsehs_webview(self):
        view = code(VIEW)
        self.assertIn("CookieManager.getInstance().setAcceptThirdPartyCookies(web, SitePolicy.THIRD_PARTY_COOKIES);", view)
        for path in (APP / "main/java/io/parseh/app").glob("*.java"):
            if path.name != "SiteActivity.java":
                self.assertNotIn("setAcceptThirdPartyCookies", path.read_text(encoding="utf-8"), path.name)

    def test_the_top_pages_request_is_held_whatever_its_method(self):
        self.assertIn("request.isForMainFrame() ? p.mainRequest(url) : p.subresource(url)", code(VIEW))

    def test_the_store_is_wiped_by_the_view_unless_kept_and_never_at_a_close(self):
        view = code(VIEW)
        self.assertIn("boolean keep = last != null && SitePolicy.keepStore(", view)
        self.assertIn("else wipe(() -> { remember(); go.run(); });", view)
        self.assertEqual(view.count("wipe("), 2, "the one call, and the method itself")
        destroy = view[view.index("protected void onDestroy()"):]
        destroy = destroy[:destroy.index("super.onDestroy();")]
        for kept in ("clearCache(true)", "clearFormData()", "clearHistory()", "clearHttpAuthUsernamePassword()"):
            self.assertIn(kept, destroy)
        application = (APP / "main/java/io/parseh/app/ParsehApplication.java").read_text(encoding="utf-8")
        self.assertIn("getPackageName().equals(Application.getProcessName())", application)
        self.assertIn("java.util.UUID.randomUUID()", application)


if __name__ == "__main__":
    unittest.main()
