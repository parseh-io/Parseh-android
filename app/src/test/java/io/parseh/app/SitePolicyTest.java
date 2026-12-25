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
        assertTrue(ketab().mainFrame(KETAB_URL, false));
    }

    @Test public void aLinkThePersonTapsIsNotFollowed() {
        SitePolicy p = ketab();
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/en/dictionary/detail/%DA%A9%D8%AA%D8%A7%D8%A8/600015", true));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/en/", true));
        // even the same page, pressed again: the view never moves on a person's tap
        assertFalse(p.mainFrame(KETAB_URL, true));
    }

    @Test public void noSecondWord() {
        SitePolicy p = ketab();
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/en/dictionary/%D8%B4%DB%8C%D8%B1", false));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/en/dictionary/detail/%DA%A9%D8%AA%D8%A7%D8%A8/600015", false));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/en/dictionary/dehkhoda/%DA%A9%D8%AA%D8%A7%D8%A8", false));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir/fa/dictionary/%D8%B4%DB%8C%D8%B1", false));
    }

    @Test public void theSitesOwnCheckMayRedirectOnItsHost() {
        SitePolicy p = ketab();
        // a check page's own redirect (no tap), on the site's host, and back to the word
        assertTrue(p.mainFrame("https://dehkhoda.ut.ac.ir/__check/challenge?r=1", false));
        assertTrue(p.mainFrame(KETAB_URL + "?ok=1", false));
        assertTrue(p.mainFrame(KETAB_URL, false));
    }

    @Test public void neverAnotherHostOrScheme() {
        SitePolicy p = ketab();
        assertFalse(p.mainFrame("https://example.org/", false));
        assertFalse(p.mainFrame("http://dehkhoda.ut.ac.ir/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8", false));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir.example.org/en/dictionary/x", false));
        assertFalse(p.mainFrame("https://user@dehkhoda.ut.ac.ir/", false));
        assertFalse(p.mainFrame("https://dehkhoda.ut.ac.ir:8443/", false));
        assertFalse(p.mainFrame("javascript:alert(1)", false));
        assertFalse(p.mainFrame("intent://x#Intent;end", false));
        assertFalse(p.mainFrame("file:///sdcard/x.html", false));
        assertFalse(p.mainFrame(null, false));
    }

    @Test public void aLoopEnds() {
        SitePolicy p = ketab();
        int loaded = 0;
        for (int i = 0; i < 50; i++) if (p.mainFrame("https://dehkhoda.ut.ac.ir/__check/" + i, false)) loaded++;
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

    // The capture

    @Test public void anEntryIsTaken() throws Exception {
        JSONObject r = ketab().capture(script("{\"state\":\"entry\",\"html\":\"<div class=words-container>x</div>\","
                + "\"heading\":\"Definition of " + KETAB + "\"}"), KETAB_URL);
        assertEquals("entry", r.getString("state"));
        assertEquals(KETAB, r.getString("word"));
        assertEquals("dehkhoda", r.getString("source"));
        assertEquals(KETAB_URL, r.getString("url"));
        assertEquals("<div class=words-container>x</div>", r.getString("html"));
    }

    @Test public void noResultsIsTaken() throws Exception {
        JSONObject r = ketab().capture(script("{\"state\":\"absent\",\"html\":\"<div class=empty>No results found.</div>\"}"),
                KETAB_URL);
        assertEquals("absent", r.getString("state"));
    }

    @Test public void notYetIsNotAnAnswer() {
        assertEquals(null, ketab().capture(script("{\"state\":\"wait\"}"), KETAB_URL));
        assertEquals(null, ketab().capture("null", KETAB_URL));
        assertEquals(null, ketab().capture(null, KETAB_URL));
    }

    @Test public void aCaptureFromAnotherPageIsNotTaken() {
        String entry = script("{\"state\":\"entry\",\"html\":\"<p>x</p>\"}");
        assertEquals(null, ketab().capture(entry, "https://dehkhoda.ut.ac.ir/__check/challenge"));
        assertEquals(null, ketab().capture(entry, "https://example.org/en/dictionary/%DA%A9%D8%AA%D8%A7%D8%A8"));
    }

    @Test public void oneCaptureOnly() throws Exception {
        SitePolicy p = ketab();
        String entry = script("{\"state\":\"entry\",\"html\":\"<p>x</p>\"}");
        assertEquals("entry", p.capture(entry, KETAB_URL).getString("state"));
        assertEquals(null, p.capture(entry, KETAB_URL));
        assertTrue(p.taken());
        assertFalse("nothing loads once the page is taken", p.mainFrame(KETAB_URL, false));
    }

    @Test public void whatCannotBeReadSaysSo() throws Exception {
        assertEquals("unreadable", ketab().capture(script("{\"state\":\"entry\"}"), KETAB_URL).getString("state"));
        assertEquals("unreadable", ketab().capture(script("{\"state\":\"other\",\"html\":\"x\"}"), KETAB_URL)
                .getString("state"));
        assertEquals("unreadable", ketab().capture("\"not json\"", KETAB_URL).getString("state"));
        String big = new String(new char[SitePolicy.HTML_MAX + 1]).replace('\0', 'x');
        JSONObject r = ketab().capture(JSONObject.quote(new JSONObject().put("state", "entry").put("html", big).toString()),
                KETAB_URL);
        assertEquals("unreadable", r.getString("state"));
        assertFalse(r.has("html"));
    }

    @Test public void closedAndRefusedAnswers() throws Exception {
        assertEquals("closed", SitePolicy.closed("dehkhoda", KETAB).getString("state"));
        assertEquals(KETAB, SitePolicy.closed("dehkhoda", KETAB).getString("word"));
    }

    // evaluateJavascript hands back the script's string value as a JSON string literal.
    private static String script(String json) { return JSONObject.quote(json); }
}
