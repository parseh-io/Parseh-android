// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.Context;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * DEBUG BUILDS ONLY (app/src/debug): the device suite's stand-in for an online dictionary's site
 * (tests/android/site_view_device.py). The release and provisional builds have their own SiteFixture, which has none.
 *
 * The suite writes `files/site-fixture.json`, {"origin": "http://127.0.0.1:<port>", "canary": "<token>"} and perhaps
 * "widget": "http://127.0.0.1:<another port>" (a check's widget, from a host of its own, loaded in a frame), and serves
 * tests/fixtures/site/ there through `adb reverse`. Before the view loads anything, the stand-in must answer
 * CANARY with exactly the token. Otherwise the view loads nothing at all: it never falls back to the real site while the
 * file is there. With no file, a debug build shows the real site, as a release does.
 */
final class SiteFixture {
    private SiteFixture() {}

    static final String FILE = "site-fixture.json";
    static final String CANARY = "/__parseh_site_fixture";

    /** {the stand-in's origin, its widget's or null}; null with no file; IOException when the canary did not answer. */
    static String[] origins(Context context) throws IOException {
        File file = new File(context.getFilesDir(), FILE);
        if (!file.isFile()) return null;
        String origin, token, widget;
        try {
            JSONObject o = new JSONObject(read(new FileInputStream(file), 4096));
            origin = o.getString("origin");
            token = o.getString("canary");
            widget = o.has("widget") ? o.getString("widget") : null;
        } catch (JSONException e) {
            throw new IOException("the stand-in's file cannot be read: nothing is loaded");
        }
        if (!origin.matches("http://127\\.0\\.0\\.1:[0-9]{4,5}") || token.length() < 16
                || widget != null && !widget.matches("http://127\\.0\\.0\\.1:[0-9]{4,5}"))
            throw new IOException("not a stand-in: nothing is loaded");
        HttpURLConnection c = (HttpURLConnection) new URL(origin + CANARY).openConnection(Proxy.NO_PROXY);
        c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(5000);
        c.setReadTimeout(5000);
        c.setUseCaches(false);
        try {
            if (c.getResponseCode() != 200 || !token.equals(read(c.getInputStream(), 4096).trim()))
                throw new IOException("the stand-in did not answer its canary: nothing is loaded");
        } finally {
            c.disconnect();
        }
        return new String[] {origin, widget};
    }

    private static String read(InputStream in, int max) throws IOException {
        try (InputStream s = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[1024];
            for (int n; (n = s.read(buf)) > 0; ) {
                out.write(buf, 0, n);
                if (out.size() > max) throw new IOException("too long");
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
