// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import org.json.JSONObject;
import org.junit.Test;

/** The limits of the site view (SiteActivity): one press, one page of the site's, one capture. */
public class SitePolicyTest {
    private static final String KETAB = "\u06a9\u062a\u0627\u0628";   // a Persian word: the address is the app's own
    private static final String KETAB_URL =
            "https://dehkhoda.ut.ac.ir/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8";

    private static SitePolicy ketab() { return new SitePolicy("dehkhoda", KETAB); }

    // The address

    @Test public void theAppMakesTheAddressFromTheWord() {
        assertEquals(KETAB_URL, ketab().start);
        assertEquals("https://dehkhoda.ut.ac.ir/en/dictionary/%D8%B3%DA%AF%20%D8%A2%D8%A8%DB%8C",
                new SitePolicy("dehkhoda", "\u0633\u06af \u0622\u0628\u06cc").start);
    }

    @Test public void onlyAKnownDictionary() {
        refused("wiktionary", "x");
        refused("", "x");
        refused(null, "x");
    }

    @Test public void aWordIsOneWordOrPhraseAndNothingElse() {
        refused("dehkhoda", "");
        refused("dehkhoda", "   ");
        refused("dehkhoda", null);
        refused("dehkhoda", "a/b");
        refused("dehkhoda", "..");
        refused("dehkhoda", "a?b");
        refused("dehkhoda", "a#b");
        refused("dehkhoda", "a\\b");
        refused("dehkhoda", "a\nb");
        refused("dehkhoda", "https://example.org/");
        refused("dehkhoda", new String(new char[SitePolicy.WORD_MAX + 1]).replace('\0', 'x'));
        assertEquals(KETAB_URL, new SitePolicy("dehkhoda", "  " + KETAB + " ").start);
    }

    private static void refused(String source, String word) {
        try {
            new SitePolicy(source, word);
            fail("taken: " + source + " " + word);
        } catch (IllegalArgumentException expected) { /* refused */ }
    }

    // Where the view goes

    @Test public void theWordsPageLoads() {
        assertTrue(ketab().navigation(KETAB_URL, true, false));
    }

    // The word's page has drawn its list (site_capture.js: "wait" with the list there).
    private static SitePolicy listShown() {
        SitePolicy p = ketab();
        assertEquals(null, p.capture(script("{\"state\":\"wait\",\"list\":true}"), KETAB_URL));
        return p;
    }

    @Test public void aLinkThePersonTapsIsNotFollowed() {
        SitePolicy p = listShown();
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/dictionary/detail/%DA%A9%D8%AA%D8%A7%D8%A8/600015", true, true));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/", true, true));
        // even the same page, pressed again: the view never moves on a person's tap
        assertFalse(p.navigation(KETAB_URL, true, true));
    }

    @Test public void noSecondWord() {
        SitePolicy p = ketab();
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/dictionary/%D8%B4%DB%8C%D8%B1", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/dictionary/detail/%DA%A9%D8%AA%D8%A7%D8%A8/600015", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/dictionary/dehkhoda/%DA%A9%D8%AA%D8%A7%D8%A8", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/fa/dictionary/%D8%B4%DB%8C%D8%B1", true, false));
    }

    // The site's check, if it does not pass by itself, is passed by hand: before any dictionary list is shown, a tap
    // on the site's own host goes, never to another word, another host, or in a frame.
    @Test public void theChecksPageCanBePassedByHand() {
        SitePolicy p = ketab();
        assertTrue(p.navigation("https://dehkhoda.ut.ac.ir/__check/verify", true, true));
        assertTrue(p.navigation(KETAB_URL, true, true));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/dictionary/%D8%B4%DB%8C%D8%B1", true, true));
        assertFalse(p.navigation("https://example.org/", true, true));
        assertTrue("a check's frame moves on a tap (the coordinator's R3)",
                p.navigation("https://captcha.example.net/frame", false, true));
        assertEquals(null, p.capture(script("{\"state\":\"wait\",\"list\":true}"), KETAB_URL));
        assertFalse("once the list is there, a tap does nothing", p.navigation("https://dehkhoda.ut.ac.ir/en/", true, true));
    }

    // Once a page has shown the list (or "No results found."), the view moves no more, by a tap or by the site.
    @Test public void afterTheListTheViewMovesNoMore() {
        SitePolicy p = listShown();
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/__check/challenge", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/en/", true, false));
        assertTrue("the word's own page may still finish loading", p.navigation(KETAB_URL, true, false));
    }

    // The view gives up after GIVE_UP_MS with neither the list nor "No results found.": it loads nothing more.
    @Test public void theViewGivesUpAfterNinetySeconds() {
        assertEquals(90_000, SitePolicy.GIVE_UP_MS);
        SitePolicy p = ketab();
        assertFalse(p.overdue(SitePolicy.GIVE_UP_MS - 1));
        assertTrue(p.overdue(SitePolicy.GIVE_UP_MS));
        assertTrue(p.givenUp());
        assertFalse(p.mainRequest(KETAB_URL));
        assertFalse(p.navigation(KETAB_URL, true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir/__check/verify", true, true));
        assertFalse(p.subresource("https://dehkhoda.ut.ac.ir/assets/site.css"));
        assertEquals(null, p.capture(JSONObject.quote("{\"state\":\"absent\",\"content\":null}"), KETAB_URL));
    }

    @Test public void aCaptureInTimeIsNotOverdue() throws Exception {
        SitePolicy p = ketab();
        assertEquals("absent", p.capture(JSONObject.quote("{\"state\":\"absent\",\"content\":null}"), KETAB_URL)
                .getString("state"));
        assertFalse("taken: nothing to give up", p.overdue(SitePolicy.GIVE_UP_MS * 2));
        assertFalse(p.givenUp());
    }

    @Test public void theSitesOwnCheckMayRedirectOnItsHost() {
        SitePolicy p = ketab();
        // a check page's own redirect (no tap), on the site's host, and back to the word
        assertTrue(p.navigation("https://dehkhoda.ut.ac.ir/__check/challenge?r=1", true, false));
        assertTrue(p.navigation(KETAB_URL + "?ok=1", true, false));
        assertTrue(p.navigation(KETAB_URL, true, false));
    }

    @Test public void neverAnotherHostOrScheme() {
        SitePolicy p = ketab();
        assertFalse(p.navigation("https://example.org/", true, false));
        assertFalse(p.navigation("http://dehkhoda.ut.ac.ir/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir.example.org/en/dictionary/x", true, false));
        assertFalse(p.navigation("https://user@dehkhoda.ut.ac.ir/", true, false));
        assertFalse(p.navigation("https://dehkhoda.ut.ac.ir:8443/", true, false));
        assertFalse(p.navigation("javascript:alert(1)", true, false));
        assertFalse(p.navigation("intent://x#Intent;end", true, false));
        assertFalse(p.navigation("file:///sdcard/x.html", true, false));
        assertFalse(p.navigation(null, true, false));
    }

    @Test public void aLoopEnds() {
        SitePolicy p = ketab();
        int loaded = 0;
        for (int i = 0; i < 50; i++) if (p.navigation("https://dehkhoda.ut.ac.ir/__check/" + i, true, false)) loaded++;
        assertEquals(SitePolicy.LOADS_MAX, loaded);
    }

    // What the page may load

    @Test public void thePageNeverReachesTheDeviceOrTheApp() {
        SitePolicy p = ketab();
        for (String url : new String[] {"http://127.0.0.1:7654/", "http://localhost/", "http://[::1]/",
                "http://0.0.0.0/", "http://10.0.2.2/", "http://192.168.1.4/", "http://172.20.0.1/",
                "http://169.254.1.1/", "https://io.parseh.app/", "http://foo.localhost/", "file:///data/x",
                "content://io.parseh.app.files/x", "http://[fe80::1]/", "http://2130706433/", "http://0x7f.1/"}) {
            assertFalse(url, p.subresource(url));
        }
    }

    @Test public void thePagesOwnPartsLoad() {
        SitePolicy p = ketab();
        assertTrue(p.subresource("https://dehkhoda.ut.ac.ir/assets/site.css"));
        assertTrue(p.subresource("https://cdn.example.net/jquery.js"));
    }

    // What else the site's page may do in the view

    // R3: a frame moves as any subresource loads, on a tap too: a public http(s) host only.
    @Test public void aFrameOfTheChecksMayLoadAndMoveOnATap() {
        SitePolicy p = ketab();
        assertTrue(p.navigation("https://captcha.example.net/frame", false, false));
        assertTrue(p.navigation("https://captcha.example.net/frame/next", false, true));
        for (boolean tap : new boolean[] {false, true}) {
            assertFalse(p.navigation("http://127.0.0.1:7654/", false, tap));
            assertFalse(p.navigation("http://192.168.1.2/", false, tap));
            assertFalse(p.navigation("https://io.parseh.app/", false, tap));
            assertFalse(p.navigation("file:///sdcard/x.html", false, tap));
        }
    }

    // R4: a request for the top page is the site's own, whatever its method (a POST is never asked of
    // shouldOverrideUrlLoading): another host or another word is refused where the request is made.
    @Test public void aRequestForTheTopPageIsTheSitesOwn() {
        SitePolicy p = ketab();
        assertTrue(p.mainRequest(KETAB_URL));
        assertTrue(p.mainRequest("https://dehkhoda.ut.ac.ir/__check/verify"));
        assertFalse(p.mainRequest("https://captcha.example.net/verify"));
        assertFalse(p.mainRequest("http://dehkhoda.ut.ac.ir/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8"));
        assertFalse(p.mainRequest("https://dehkhoda.ut.ac.ir/en/dictionary/%D8%B4%DB%8C%D8%B1"));
        assertFalse(p.mainRequest("https://127.0.0.1/"));
        assertTrue(p.overdue(SitePolicy.CAP_MS));
        assertFalse("given up: nothing", p.mainRequest(KETAB_URL));
    }

    // Once the list is shown, the top page's request is the word's own page only, as for navigation(): a request
    // shouldOverrideUrlLoading is not asked about (a POST) is held the same.
    @Test public void afterTheListTheTopPagesRequestIsTheWordsOnly() {
        SitePolicy p = listShown();
        assertTrue(p.mainRequest(KETAB_URL));
        assertFalse(p.mainRequest("https://dehkhoda.ut.ac.ir/file.bin"));
        assertFalse(p.mainRequest("https://dehkhoda.ut.ac.ir/__check/verify"));
    }

    // R1: 90 s from the last touch (the open counts as the first), never past 5 minutes from the open.
    @Test public void aTouchMovesTheDeadlineNeverPastTheCap() {
        assertEquals(90_000, SitePolicy.GIVE_UP_MS);
        assertEquals(300_000, SitePolicy.CAP_MS);
        SitePolicy p = ketab();
        p.touched(60_000);
        assertFalse(p.overdue(100_000));
        assertEquals(50_000, p.remaining(100_000));
        assertFalse(p.overdue(149_999));
        assertTrue(p.overdue(150_000));
        SitePolicy q = ketab();
        for (long t = 60_000; t < SitePolicy.CAP_MS; t += 60_000) q.touched(t);
        assertEquals(1, q.remaining(SitePolicy.CAP_MS - 1));
        assertFalse(q.overdue(SitePolicy.CAP_MS - 1));
        assertTrue("the cap, however recent the touch", q.overdue(SitePolicy.CAP_MS));
    }

    // R2: the view's own store takes third-party cookies (a check's widget, on a host of its own, may need them).
    @Test public void theViewTakesThirdPartyCookies() {
        assertTrue(SitePolicy.THIRD_PARTY_COOKIES);
    }

    // R5: the view's cookies and storage are kept from one view to the next while the app runs; wiped when the app's
    // main process started again since, or when the last view closed more than 24 hours ago.
    @Test public void theStoreIsKeptWhileTheAppRunsAndADay() {
        long day = 24L * 60 * 60 * 1000, closed = 1_000_000_000_000L;
        assertEquals(day, SitePolicy.KEEP_MS);
        assertTrue(SitePolicy.keepStore("g1", "g1", closed, closed + 1));
        assertTrue(SitePolicy.keepStore("g1", "g1", closed, closed + day));
        assertFalse("a day and a moment", SitePolicy.keepStore("g1", "g1", closed, closed + day + 1));
        assertFalse("the app started again", SitePolicy.keepStore("g1", "g2", closed, closed + 1));
        assertFalse("no view before", SitePolicy.keepStore(null, "g1", 0, closed));
        assertFalse("no generation", SitePolicy.keepStore("g1", null, closed, closed + 1));
        assertFalse("a clock set back", SitePolicy.keepStore("g1", "g1", closed, closed - 1));
    }

    @Test public void noDownloadNoWindowNoPermissionNoFile() {
        assertFalse(SitePolicy.MULTIPLE_WINDOWS);
        assertFalse(SitePolicy.OPEN_WINDOWS);
        assertFalse(SitePolicy.NEW_WINDOW);
        assertFalse(SitePolicy.DOWNLOADS);
        assertFalse(SitePolicy.FILE_ACCESS);
        assertFalse(SitePolicy.CONTENT_ACCESS);
        assertFalse(SitePolicy.GEOLOCATION);
        assertFalse(SitePolicy.FILE_CHOOSER);
        assertEquals(0, SitePolicy.PERMISSIONS_GRANTED.length);
    }

    // The capture: the one shape agreed with Parseh's link extension

    private static final String BLOCK = "{\"key\":\"600015\",\"dictionary\":\"d\",\"headword\":\"" + KETAB
            + "\",\"pron\":\"\",\"source\":\"s\",\"pos\":\"p\",\"body\":\"one || two\"}";

    private static String entry(String blocks) {
        return script("{\"state\":\"entry\",\"content\":{\"summary\":{\"shown\":1,\"total\":1},\"blocks\":[" + blocks + "]}}");
    }

    @Test public void anEntryIsTaken() throws Exception {
        JSONObject r = ketab().capture(entry(BLOCK), KETAB_URL);
        assertEquals("entry", r.getString("state"));
        assertEquals(KETAB, r.getString("word"));
        assertEquals("dehkhoda", r.getString("source"));
        assertEquals(KETAB_URL, r.getString("url"));
        JSONObject block = r.getJSONObject("content").getJSONArray("blocks").getJSONObject(0);
        assertEquals("one || two", block.getString("body"));
        assertEquals("600015", block.getString("key"));
        assertEquals(1, r.getJSONObject("content").getJSONObject("summary").getInt("total"));
    }

    @Test public void noResultsIsTaken() throws Exception {
        JSONObject r = ketab().capture(script("{\"state\":\"absent\",\"content\":null}"), KETAB_URL);
        assertEquals("absent", r.getString("state"));
        assertTrue(r.isNull("content"));
    }

    @Test public void notYetIsNotAnAnswer() {
        assertEquals(null, ketab().capture(script("{\"state\":\"wait\"}"), KETAB_URL));
        assertEquals(null, ketab().capture("null", KETAB_URL));
        assertEquals(null, ketab().capture(null, KETAB_URL));
    }

    @Test public void aCaptureFromAnotherPageIsNotTaken() {
        assertEquals(null, ketab().capture(entry(BLOCK), "https://dehkhoda.ut.ac.ir/__check/challenge"));
        assertEquals(null, ketab().capture(entry(BLOCK), "https://example.org/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8"));
    }

    @Test public void oneCaptureOnlyAndThenNothingLoads() throws Exception {
        SitePolicy p = ketab();
        assertEquals("entry", p.capture(entry(BLOCK), KETAB_URL).getString("state"));
        assertEquals(null, p.capture(entry(BLOCK), KETAB_URL));
        assertTrue(p.taken());
        assertFalse(p.navigation(KETAB_URL, true, false));
        assertFalse(p.subresource("https://dehkhoda.ut.ac.ir/assets/site.css"));
    }

    @Test public void onlyTheAgreedFieldsGoOn() throws Exception {
        String extra = BLOCK.replace("{\"key\"", "{\"html\":\"<script>x</script>\",\"key\"");
        JSONObject block = ketab().capture(entry(extra), KETAB_URL).getJSONObject("content")
                .getJSONArray("blocks").getJSONObject(0);
        assertFalse(block.has("html"));
        assertEquals(7, block.length());
    }

    @Test public void whatCannotBeReadSaysSo() throws Exception {
        String[] bad = {
            script("{\"state\":\"entry\"}"),
            script("{\"state\":\"entry\",\"content\":{\"blocks\":[]}}"),
            script("{\"state\":\"entry\",\"content\":{\"blocks\":[{\"body\":3}]}}"),
            script("{\"state\":\"absent\",\"content\":{\"blocks\":[]}}"),
            script("{\"state\":\"other\"}"),
            script("{\"state\":\"unreadable\"}"),
            "\"not json\"",
            "42",
        };
        for (String raw : bad) {
            JSONObject r = ketab().capture(raw, KETAB_URL);
            assertEquals(raw, "unreadable", r.getString("state"));
            assertTrue(raw, r.isNull("content"));
            assertEquals(KETAB_URL, r.getString("url"));
        }
    }

    // The size limit, as the link extension keeps it: whole blocks in order, `truncated` when any were left out,
    // "unreadable" only when the first block alone is too long.

    private static String block(String key, int bodyChars) {
        return BLOCK.replace("600015", key).replace("one || two", new String(new char[bodyChars]).replace('\0', 'x'));
    }

    private static String blocks(int n, int bodyChars) {
        StringBuilder out = new StringBuilder();
        for (int i = 1; i <= n; i++) out.append(i > 1 ? "," : "").append(block(String.valueOf(i), bodyChars));
        return out.toString();
    }

    @Test public void wholeBlocksInOrderUpToTheLimit() throws Exception {
        JSONObject r = ketab().capture(entry(blocks(5, 60_000)), KETAB_URL);
        assertEquals("entry", r.getString("state"));
        org.json.JSONArray kept = r.getJSONObject("content").getJSONArray("blocks");
        assertEquals(3, kept.length());
        for (int i = 0; i < 3; i++) {
            assertEquals(String.valueOf(i + 1), kept.getJSONObject(i).getString("key"));
            assertEquals("never cut inside a block", 60_000, kept.getJSONObject(i).getString("body").length());
        }
        assertEquals(3, r.getJSONObject("truncated").getInt("kept"));
        assertEquals(5, r.getJSONObject("truncated").getInt("of"));
        assertEquals(2, r.getJSONObject("truncated").length());
        assertTrue(r.toString().length() < SitePolicy.ANSWER_MAX);
        assertEquals("the summary as the site says it", 1,
                r.getJSONObject("content").getJSONObject("summary").getInt("total"));
    }

    @Test public void nothingLeftOutNoTruncated() throws Exception {
        JSONObject r = ketab().capture(entry(blocks(3, 100)), KETAB_URL);
        assertEquals(3, r.getJSONObject("content").getJSONArray("blocks").length());
        assertFalse(r.has("truncated"));
    }

    @Test public void theFirstHundredOfAPageWithMore() throws Exception {
        String raw = JSONObject.quote("{\"state\":\"entry\",\"count\":150,\"content\":{\"summary\":null,\"blocks\":["
                + blocks(SitePolicy.BLOCKS_MAX, 10) + "]}}");
        JSONObject r = ketab().capture(raw, KETAB_URL);
        assertEquals(100, r.getJSONObject("content").getJSONArray("blocks").length());
        assertEquals(100, r.getJSONObject("truncated").getInt("kept"));
        assertEquals(150, r.getJSONObject("truncated").getInt("of"));
        assertFalse("the page's count is not part of the shape", r.has("count"));
        // more blocks than the script sends: the first hundred
        JSONObject more = ketab().capture(entry(blocks(SitePolicy.BLOCKS_MAX + 1, 10)), KETAB_URL);
        assertEquals(100, more.getJSONObject("content").getJSONArray("blocks").length());
        assertEquals(101, more.getJSONObject("truncated").getInt("of"));
    }

    @Test public void theFirstBlockAloneTooLongIsUnreadable() throws Exception {
        JSONObject r = ketab().capture(entry(blocks(2, SitePolicy.ANSWER_MAX)), KETAB_URL);
        assertEquals("unreadable", r.getString("state"));
        assertTrue(r.isNull("content"));
        assertFalse(r.has("truncated"));
    }

    @Test public void closedSaysWhichWord() throws Exception {
        assertEquals("closed", SitePolicy.closed("dehkhoda", KETAB).getString("state"));
        assertEquals(KETAB, SitePolicy.closed("dehkhoda", KETAB).getString("word"));
    }

    // The device suite's stand-in for the site (a debug build only: SiteFixture)

    @Test public void theStandInIsOneLoopbackOriginAndNothingElse() {
        SitePolicy p = new SitePolicy("dehkhoda", KETAB, "http://127.0.0.1:8765");
        assertEquals("http://127.0.0.1:8765/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8", p.start);
        assertTrue(p.navigation(p.start, true, false));
        assertTrue(p.subresource("http://127.0.0.1:8765/site.css"));
        assertFalse(p.subresource("http://127.0.0.1:7654/"));
        assertFalse(p.navigation(KETAB_URL, true, false));
        assertFalse(p.subresource("https://dehkhoda.ut.ac.ir/assets/site.css"));
        assertFalse("the stand-in loads nothing from anywhere else", p.subresource("https://cdn.example.net/x.js"));
        for (String origin : new String[] {"https://dehkhoda.ut.ac.ir", "http://10.0.2.2:8765", "http://127.0.0.1",
                "http://127.0.0.1:8765/", "http://localhost:8765", "http://127.0.0.1:99999", ""}) {
            try {
                new SitePolicy("dehkhoda", KETAB, origin);
                fail("taken: " + origin);
            } catch (IllegalArgumentException expected) { /* refused */ }
        }
        assertEquals(KETAB_URL, new SitePolicy("dehkhoda", KETAB, null).start);
    }

    // The owner's real press (2026-12-26) met a check whose widget comes from a host of its own: the stand-in has a
    // second origin for it, a frame's host and never the top page's.
    @Test public void theStandInsWidgetLoadsInAFrameAndNeverAsTheTopPage() {
        SitePolicy p = new SitePolicy("dehkhoda", KETAB, "http://127.0.0.1:8765", "http://127.0.0.1:8767");
        assertTrue(p.navigation(p.start, true, false));
        assertTrue("the check's frame", p.navigation("http://127.0.0.1:8767/frame", false, false));
        assertTrue("the frame's own requests", p.subresource("http://127.0.0.1:8767/verify"));
        assertFalse("never the top page", p.navigation("http://127.0.0.1:8767/frame", true, false));
        assertFalse("never the top page, on a tap either", p.navigation("http://127.0.0.1:8767/frame", true, true));
        assertFalse("another loopback port still never", p.subresource("http://127.0.0.1:8766/leak"));
        assertTrue(new SitePolicy("dehkhoda", KETAB, "http://127.0.0.1:8765", null)
                .navigation(KETAB_URL.replace("https://dehkhoda.ut.ac.ir", "http://127.0.0.1:8765"), true, false));
        for (String widget : new String[] {"http://127.0.0.1:8765", "https://arcaptcha.example", "http://10.0.2.2:8767",
                "http://127.0.0.1:80", "http://127.0.0.1:8767/"}) {
            try {
                new SitePolicy("dehkhoda", KETAB, "http://127.0.0.1:8765", widget);
                fail("taken: " + widget);
            } catch (IllegalArgumentException expected) { /* refused */ }
        }
        try {
            new SitePolicy("dehkhoda", KETAB, null, "http://127.0.0.1:8767");
            fail("a widget without a stand-in");
        } catch (IllegalArgumentException expected) { /* refused */ }
    }

    // evaluateJavascript hands back the script's string value as a JSON string literal.
    private static String script(String json) { return JSONObject.quote(json); }
}
