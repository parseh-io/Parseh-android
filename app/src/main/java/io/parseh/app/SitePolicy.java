// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * The limits of the site view (SiteActivity), in plain Java so the host's unit tests hold them.
 *
 * A dictionary whose site a program cannot read (Parseh's docs/dictionary.md, "Online dictionaries": Dehkhoda answers
 * a program with a check that a person's browser passes by itself) is read one word at a time from the site's own page,
 * shown to the person. One press, one page, one capture:
 *  - the app makes the address from the word; a page never hands the app an address;
 *  - the view follows no link the person taps and loads no second word; only the site's own redirects on its own host
 *    (its check) go through, a few times at most;
 *  - nothing the site's page loads reaches the device's own Parseh, the app's host or a private address;
 *  - when the word's page holds the entries or the site's "No results found.", its main content is taken once, and the
 *    view loads nothing more.
 */
final class SitePolicy {
    static final int WORD_MAX = 64;
    // The capture crosses to the page's process in an Intent: a String of this many chars stays well inside Binder's limit.
    static final int HTML_MAX = 200_000;
    // The site's own check may redirect a few times before the word's page.
    static final int LOADS_MAX = 8;
    static final String APP_HOST = "io.parseh.app";

    private static final class Source {
        final String host, path;
        Source(String host, String path) { this.host = host; this.path = path; }
    }

    // The dictionaries the app knows how to show: a fixed list, never one from a page.
    private static Source source(String key) {
        if ("dehkhoda".equals(key)) return new Source("dehkhoda.ut.ac.ir", "/en/dictionary/");
        return null;
    }

    final String key, word, start;
    private final Source site;
    private final String startPath;   // decoded
    private int loads;
    private boolean taken;

    SitePolicy(String key, String word) {
        site = source(key);
        if (site == null) throw new IllegalArgumentException("not a dictionary the app shows: " + key);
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
        start = "https://" + site.host + site.path + encode(w);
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

    /** May the view's main frame go to URL? `gesture`: the person tapped for it. */
    boolean mainFrame(String url, boolean gesture) {
        if (taken || gesture) return false;
        URI u = onSite(url);
        if (u == null) return false;
        String path = u.getPath() == null ? "" : u.getPath();
        // Another of the site's dictionary pages is another word, or another page of the word: never.
        if (path.contains("/dictionary/") && !path.equals(startPath)) return false;
        if (loads >= LOADS_MAX) return false;
        loads++;
        return true;
    }

    /** May the site's page load URL (a script, a style, a picture, the check's own requests)? */
    boolean subresource(String url) {
        URI u = parse(url);
        if (u == null) return false;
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
        java.util.regex.Matcher q = QUAD.matcher(host);
        if (!q.matches()) return false;   // 2130706433, 0x7f.1 and the other spellings of an address
        int a = Integer.parseInt(q.group(1)), b = Integer.parseInt(q.group(2));
        for (int i = 1; i <= 4; i++) if (Integer.parseInt(q.group(i)) > 255) return false;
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

    // https, the site's host itself, no user, no port.
    private URI onSite(String url) {
        URI u = parse(url);
        if (u == null || !"https".equalsIgnoreCase(u.getScheme()) || u.getRawUserInfo() != null || u.getPort() != -1
                || u.getHost() == null || !u.getHost().equalsIgnoreCase(site.host)) return null;
        return u;
    }

    private boolean onWordsPage(String url) {
        URI u = onSite(url);
        return u != null && startPath.equals(u.getPath());
    }

    /**
     * What site_capture.js answered on the page at URL, as evaluateJavascript hands it back (a JSON string literal of
     * the script's JSON). Null: not yet (the check, the page still loading). Otherwise the one answer, after which the
     * view takes nothing more: {state: entry | absent | unreadable, source, word, url, html?, heading?}.
     */
    JSONObject capture(String raw, String url) {
        if (taken || raw == null || raw.equals("null") || !onWordsPage(url)) return null;
        JSONObject said;
        try {
            Object value = new JSONTokener(raw).nextValue();
            if (!(value instanceof String)) return answer("unreadable");
            said = new JSONObject((String) value);
        } catch (JSONException e) {
            return answer("unreadable");
        }
        String state = said.optString("state");
        if (state.equals("wait")) return null;
        if (!state.equals("entry") && !state.equals("absent")) return answer("unreadable");
        Object html = said.opt("html");
        if (!(html instanceof String) || ((String) html).isEmpty() || ((String) html).length() > HTML_MAX)
            return answer("unreadable");
        JSONObject out = answer(state);
        try {
            out.put("html", html);
            String heading = said.optString("heading");
            if (!heading.isEmpty() && heading.length() <= 200) out.put("heading", heading);
        } catch (JSONException e) { return answer("unreadable"); }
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
