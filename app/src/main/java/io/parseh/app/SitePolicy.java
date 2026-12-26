// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The limits of the site view (SiteActivity), in plain Java so the host's unit tests hold them.
 *
 * A dictionary whose site a program cannot read (Parseh's docs/dictionary.md, "Online dictionaries": Dehkhoda answers
 * a program with a check that a person's browser passes by itself) is read one word at a time from the site's own page,
 * shown to the person. One press, one page, one capture:
 *  - the app makes the address from the word; a page never hands the app an address;
 *  - the top page is the word's page only, or the site's own check on the site's own host on its way there; the view
 *    follows no link the person taps once the list is shown and loads no second word; a frame of the check may load
 *    and move, on a tap too, from any public host;
 *  - nothing the site's page loads reaches the device's own Parseh, the app's host or a private address;
 *  - no download, no window, no permission, no file, no file chooser;
 *  - when the word's page holds an entry block or the site's "No results found.", it is taken once, in the one shape
 *    agreed with Parseh's link extension, and the view loads nothing more.
 */
final class SitePolicy {
    static final int WORD_MAX = 64;
    // The answer crosses to the page's process in an Intent: a String this long stays well inside Binder's limit.
    // Over it, whole blocks are left out from the end (`truncated`), as the link extension does.
    static final int ANSWER_MAX = 200_000;
    // What the capture script may hand back within the view's own process, before the blocks are counted.
    static final int RAW_MAX = 8_000_000;
    static final int BLOCKS_MAX = 100;
    // The site's own check may redirect a few times before the word's page.
    static final int LOADS_MAX = 8;
    // With neither the list nor "No results found." this long after the person's last touch (the open counts as the
    // first), the view gives up; never later than CAP_MS after the open. It never sits open on some other page.
    static final long GIVE_UP_MS = 90_000, CAP_MS = 300_000;
    // The view's cookies and storage are kept from one view to the next for this long, while the app's main process
    // runs (keepStore); the cache, form data and history go at every close.
    static final long KEEP_MS = 24L * 60 * 60 * 1000;
    // Written anew by the main process at each of its starts (ParsehApplication), read by the view at its open.
    static final String GENERATION_FILE = "site-generation";
    static final String APP_HOST = "io.parseh.app";

    // What the view's WebView may do, set from here by SiteActivity.
    static final boolean MULTIPLE_WINDOWS = false, OPEN_WINDOWS = false, NEW_WINDOW = false, DOWNLOADS = false,
            FILE_ACCESS = false, CONTENT_ACCESS = false, GEOLOCATION = false, FILE_CHOOSER = false;
    // A check's widget on a host of its own may need its cookies: the view's own store takes them (Parseh's never).
    static final boolean THIRD_PARTY_COOKIES = true;
    static final String[] PERMISSIONS_GRANTED = {};

    // A block's fields, as the link extension reads them too: each the element's text, unsplit.
    static final String[] FIELDS = {"key", "dictionary", "headword", "pron", "source", "pos", "body"};

    private static final class Site {
        final String scheme, host, path;
        final int port;
        Site(String scheme, String host, int port, String path) {
            this.scheme = scheme; this.host = host; this.port = port; this.path = path;
        }
        String origin() { return scheme + "://" + host + (port == -1 ? "" : ":" + port); }
    }

    // The dictionaries the app knows how to show: a fixed list, never one from a page.
    private static Site site(String key) {
        if ("dehkhoda".equals(key)) return new Site("https", "dehkhoda.ut.ac.ir", -1, "/en/dictionary/");
        return null;
    }

    // The device suite's stand-in: one origin on the device's loopback, given only by a debug build's SiteFixture.
    private static final Pattern FIXTURE = Pattern.compile("http://127\\.0\\.0\\.1:([0-9]{2,5})");

    final String key, word, start;
    private final Site site;
    private final boolean standIn;
    private final Site widget;   // the stand-in's second origin, a check widget's own host: frames and requests only
    private final String startPath;   // decoded
    private int loads;
    private volatile boolean taken;   // read by subresource on the WebView's own thread
    private volatile boolean listShown;   // read by mainRequest on the WebView's own thread
    private volatile boolean givenUp;
    private long touched;   // the last touch, since the open

    SitePolicy(String key, String word) { this(key, word, null, null); }

    SitePolicy(String key, String word, String fixtureOrigin) { this(key, word, fixtureOrigin, null); }

    /**
     * FIXTURE_ORIGIN: null, or the stand-in a debug build's SiteFixture gives in the site's place. FIXTURE_WIDGET: null,
     * or a second stand-in origin for the host a check's widget comes from (on the real site, any public host may load
     * in a frame); it is never the top page.
     */
    SitePolicy(String key, String word, String fixtureOrigin, String fixtureWidget) {
        Site real = site(key);
        if (real == null) throw new IllegalArgumentException("not a dictionary the app shows: " + key);
        if (fixtureOrigin == null) {
            site = real;
            standIn = false;
        } else {
            Matcher m = FIXTURE.matcher(fixtureOrigin);
            int port = m.matches() ? Integer.parseInt(m.group(1)) : -1;
            if (port < 1024 || port > 65535) throw new IllegalArgumentException("not a stand-in: " + fixtureOrigin);
            site = new Site("http", "127.0.0.1", port, real.path);
            standIn = true;
        }
        if (fixtureWidget == null) widget = null;
        else {
            Matcher m = FIXTURE.matcher(fixtureWidget);
            int port = m.matches() ? Integer.parseInt(m.group(1)) : -1;
            if (!standIn || port < 1024 || port > 65535 || port == site.port)
                throw new IllegalArgumentException("not a stand-in's widget: " + fixtureWidget);
            widget = new Site("http", "127.0.0.1", port, "/");
        }
        String w = word == null ? "" : word.trim();
        if (w.isEmpty() || w.length() > WORD_MAX || w.equals(".") || w.equals(".."))
            throw new IllegalArgumentException("not a word");
        for (int i = 0; i < w.length(); i++) {
            char c = w.charAt(i);
            if (Character.isISOControl(c) || "/\\?#%".indexOf(c) >= 0) throw new IllegalArgumentException("not a word");
        }
        this.key = key;
        this.word = w;
        startPath = site.path + w;
        start = site.origin() + site.path + encode(w);
    }

    /** Percent-encodes every byte but RFC 3986's unreserved characters. */
    static String encode(String text) {
        StringBuilder out = new StringBuilder();
        for (byte b : text.getBytes(StandardCharsets.UTF_8)) {
            int c = b & 0xff;
            if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || "-._~".indexOf(c) >= 0)
                out.append((char) c);
            else out.append('%').append(String.format(Locale.ROOT, "%02X", c));
        }
        return out.toString();
    }

    boolean taken() { return taken; }

    boolean givenUp() { return givenUp; }

    /** The person touched the view ELAPSED after its open: the deadline moves, never past CAP_MS. */
    void touched(long elapsed) { touched = Math.max(touched, elapsed); }

    /** How long, at ELAPSED since the open, until the view gives up. */
    long remaining(long elapsed) { return Math.min(touched + GIVE_UP_MS, CAP_MS) - elapsed; }

    /** True, once, when the deadline has passed at ELAPSED with nothing taken: from then on nothing loads. */
    boolean overdue(long elapsed) {
        if (taken || remaining(elapsed) > 0) return false;
        givenUp = true;
        taken = true;
        return true;
    }

    /**
     * Is the view's kept store the one to use? Only when the app's main process has not started again since the last
     * view (the generation STORE was written in is APP's now) and that view closed at most KEEP_MS before NOW.
     */
    static boolean keepStore(String store, String app, long closedAt, long now) {
        return store != null && store.equals(app) && now >= closedAt && now - closedAt <= KEEP_MS;
    }

    /**
     * May the view go to URL? `mainFrame`: the top page, else a frame inside it; `gesture`: the person tapped for it.
     * A frame never moves on a tap. The top page moves on a tap only while no dictionary list has been shown: that is
     * the site's check, which the person may have to pass by hand, and then only on the site's own host and never to
     * another word. Once the word's page shows its list, a tap does nothing.
     */
    boolean navigation(String url, boolean mainFrame, boolean gesture) {
        if (taken) return false;
        if (!mainFrame) return subresource(url);   // a frame moves, on a tap too, as any subresource loads
        if (gesture && listShown) return false;
        // Once the list was shown, only the word's page itself may still load: the site moves the view no more.
        if (listShown && (onSite(url) == null || !startPath.equals(onSite(url).getPath()))) return false;
        URI u = onSite(url);
        if (u == null) return false;
        String path = u.getPath() == null ? "" : u.getPath();
        // Another of the site's dictionary pages is another word, or another page of the word: never.
        if (path.contains("/dictionary/") && !path.equals(startPath)) return false;
        if (loads >= LOADS_MAX) return false;
        loads++;
        return true;
    }

    /**
     * May the request for the TOP page, whatever its method, go to URL? shouldOverrideUrlLoading is never asked for a
     * POST: here a form the check posts still stays on the site's own host and never asks for another word.
     */
    boolean mainRequest(String url) {
        if (taken) return false;
        URI u = onSite(url);
        if (u == null) return false;
        String path = u.getPath() == null ? "" : u.getPath();
        // Once the list is shown, only the word's own page, as navigation() has it for what it is asked.
        if (listShown) return path.equals(startPath);
        return !path.contains("/dictionary/") || path.equals(startPath);
    }

    /** May the site's page load URL (a script, a style, a picture, the check's own requests)? */
    boolean subresource(String url) {
        if (taken) return false;
        URI u = parse(url);
        if (u == null) return false;
        // The stand-in loads only from itself, and from its widget's origin when it has one.
        if (standIn) return onSite(url) != null || (widget != null && on(widget, url) != null);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        if (!scheme.equals("https") && !scheme.equals("http")) return false;
        String host = u.getHost();
        if (host == null || host.isEmpty()) return false;
        return publicHost(host.toLowerCase(Locale.ROOT));
    }

    private static final Pattern NUMERIC = Pattern.compile("(0x[0-9a-f]*|[0-9]+)(\\.(0x[0-9a-f]*|[0-9]+))*\\.?");
    private static final Pattern QUAD = Pattern.compile("(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})");

    private static boolean publicHost(String host) {
        if (host.startsWith("[") || host.contains(":")) return false;   // an address literal of IPv6: never needed
        if (host.equals("localhost") || host.endsWith(".localhost") || host.equals(APP_HOST)
                || host.endsWith("." + APP_HOST)) return false;
        if (!NUMERIC.matcher(host).matches()) return true;
        Matcher q = QUAD.matcher(host);
        if (!q.matches()) return false;   // 2130706433, 0x7f.1 and the other spellings of an address
        for (int i = 1; i <= 4; i++) if (Integer.parseInt(q.group(i)) > 255) return false;
        int a = Integer.parseInt(q.group(1)), b = Integer.parseInt(q.group(2));
        if (a == 0 || a == 10 || a == 127 || a >= 224) return false;
        if (a == 169 && b == 254) return false;
        if (a == 172 && b >= 16 && b <= 31) return false;
        if (a == 192 && b == 168) return false;
        if (a == 100 && b >= 64 && b <= 127) return false;
        return true;
    }

    private static URI parse(String url) {
        if (url == null) return null;
        try { return new URI(url); } catch (URISyntaxException e) { return null; }
    }

    // The site's scheme and host itself, its port, no user.
    private URI onSite(String url) { return on(site, url); }

    private static URI on(Site site, String url) {
        URI u = parse(url);
        if (u == null || !site.scheme.equalsIgnoreCase(u.getScheme()) || u.getRawUserInfo() != null
                || u.getPort() != site.port || u.getHost() == null || !u.getHost().equalsIgnoreCase(site.host))
            return null;
        return u;
    }

    private boolean onWordsPage(String url) {
        URI u = onSite(url);
        return u != null && startPath.equals(u.getPath());
    }

    /**
     * What site_capture.js answered on the page at URL, as evaluateJavascript hands it back (a JSON string literal of
     * the script's JSON). Null: not yet (the check, the page still loading). Otherwise the one answer, after which the
     * view takes nothing more: {state: entry | absent | unreadable, source, word, url, content?}, where content is
     * {summary, blocks: [{key, dictionary, headword, pron, source, pos, body}]} for an entry and null when absent.
     */
    JSONObject capture(String raw, String url) {
        if (taken || raw == null || raw.equals("null") || !onWordsPage(url)) return null;
        if (raw.length() > RAW_MAX) return unreadable();
        JSONObject said;
        try {
            Object value = new JSONTokener(raw).nextValue();
            if (!(value instanceof String)) return unreadable();
            said = new JSONObject((String) value);
        } catch (JSONException e) {
            return unreadable();
        }
        String state = said.optString("state");
        if (state.equals("wait")) {
            if (said.optBoolean("list")) listShown = true;
            return null;
        }
        try {
            if (state.equals("absent") && said.has("content") && said.isNull("content")) {
                return answer("absent").put("content", JSONObject.NULL);
            }
            if (state.equals("entry")) {
                JSONObject entry = entry(said);
                if (entry != null) return entry;
            }
        } catch (JSONException e) { /* below */ }
        return unreadable();
    }

    private JSONObject unreadable() {
        try { return answer("unreadable").put("content", JSONObject.NULL); }
        catch (JSONException e) { throw new IllegalStateException(e); }
    }

    /**
     * The entry's answer: the agreed fields only, each a string; whole blocks in order while the answer stays under
     * ANSWER_MAX, at most BLOCKS_MAX; `truncated: {kept, of}` when any were left out (`of`: the entries the page had).
     * Null where the blocks are not that, or where even the first block alone is too long.
     */
    private JSONObject entry(JSONObject said) throws JSONException {
        JSONObject content = said.optJSONObject("content");
        if (content == null) return null;
        JSONArray blocks = content.optJSONArray("blocks");
        if (blocks == null || blocks.length() == 0) return null;
        int of = Math.max(blocks.length(), said.optInt("count", 0));
        JSONArray clean = new JSONArray();
        for (int i = 0; i < blocks.length() && i < BLOCKS_MAX; i++) {
            JSONObject b = blocks.optJSONObject(i);
            if (b == null) return null;
            JSONObject k = new JSONObject();
            for (String field : FIELDS) {
                Object v = b.opt(field);
                if (v == null) v = "";
                if (!(v instanceof String)) return null;
                k.put(field, v);
            }
            clean.put(k);
        }
        Object summary = JSONObject.NULL;
        JSONObject s = content.optJSONObject("summary");
        if (s != null && s.opt("shown") instanceof Number && s.opt("total") instanceof Number)
            summary = new JSONObject().put("shown", s.getInt("shown")).put("total", s.getInt("total"));
        JSONObject out = plain("entry", key, word, start);
        JSONArray kept = new JSONArray();
        out.put("content", new JSONObject().put("summary", summary).put("blocks", kept));
        // The room the `truncated` field may take, counted from the start so the limit holds with it.
        int room = ANSWER_MAX - new JSONObject().put("truncated",
                new JSONObject().put("kept", BLOCKS_MAX).put("of", Integer.MAX_VALUE)).toString().length();
        int length = out.toString().length();
        for (int i = 0; i < clean.length(); i++) {
            String block = clean.getJSONObject(i).toString();
            if (length + block.length() + 1 >= room) break;   // the block and its comma
            kept.put(clean.getJSONObject(i));
            length += block.length() + 1;
        }
        if (kept.length() == 0) return null;
        if (kept.length() < of) out.put("truncated", new JSONObject().put("kept", kept.length()).put("of", of));
        taken = true;
        return out;
    }

    private JSONObject answer(String state) {
        taken = true;
        return plain(state, key, word, start);
    }

    /** The answer when the person closed the view before the page was taken. */
    static JSONObject closed(String key, String word) { return plain("closed", key, word, null); }

    private static JSONObject plain(String state, String key, String word, String url) {
        try {
            JSONObject o = new JSONObject().put("state", state).put("source", key).put("word", word);
            if (url != null) o.put("url", url);
            return o;
        } catch (JSONException e) { throw new IllegalStateException(e); }
    }
}
