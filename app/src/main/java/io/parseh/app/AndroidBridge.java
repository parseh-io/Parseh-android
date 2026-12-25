// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.StatFs;
import android.util.Base64;
import android.webkit.URLUtil;
import android.webkit.WebView;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebViewCompat;

import io.parseh.app.mt.TranslatorException;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class AndroidBridge {
    private final MainActivity activity;
    // Short ordered steps: a file the page hands over in parts (save, share).
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    // Long copies (a backup, an export of gigabytes) have their own thread, so a share or a save the page
    // starts meanwhile never waits for them.
    private final ExecutorService streams = Executors.newSingleThreadExecutor();
    private final Map<String, Transfer> transfers = new HashMap<>(); // used on io only
    private volatile boolean closed;
    private volatile int document;
    // The app's translator (Parseh's docs/app.md, "The app's translator"), made on the page's first call.
    private Translator translator;

    private class Reply {
        final JavaScriptReplyProxy port;
        final int id, page;
        Reply(JavaScriptReplyProxy port, int id) { this.port = port; this.id = id; this.page = document; }

        void done(Object value) { send("value", value); }
        void error(Exception e) { send("error", e.getMessage() == null ? e.toString() : e.getMessage(), null); }
        // The translator's failures carry the code Parseh's page reads: "memory", "files" or "runtime".
        void failed(TranslatorException e) { send("error", e.getMessage(), e.code); }
        private void send(String field, Object value) { send(field, value, null); }
        private void send(String field, Object value, String code) {
            activity.runOnUiThread(() -> {
                if (closed || page != document) return;
                if (port == null) {
                    if (field.equals("error")) Toast.makeText(activity, String.valueOf(value), Toast.LENGTH_LONG).show();
                    return;
                }
                try {
                    JSONObject reply = new JSONObject().put("id", id)
                            .put(field, value == null ? JSONObject.NULL : value);
                    if (code != null) reply.put("code", code);
                    port.postMessage(reply.toString());
                } catch (Exception ignored) { /* The frame may already have left. */ }
            });
        }
    }

    AndroidBridge(MainActivity owner, WebView web, String origin) throws Exception {
        activity = owner;
        StringBuilder script = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                owner.getAssets().open("bridge.js"), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) script.append(line).append('\n');
        }
        String version = owner.getPackageManager().getPackageInfo(owner.getPackageName(), 0).versionName;
        script.append('(').append(JSONObject.quote(Engine.deviceId(owner))).append(',')
                .append(JSONObject.quote(version)).append(',').append(owner.needsJobPermission()).append(',')
                .append(PlayerHost.offered(owner)).append(',').append(true).append(',')
                .append(android.os.Build.VERSION.SDK_INT >= 28).append(");");
        WebViewCompat.addWebMessageListener(web, "ParsehHost", Collections.singleton(origin),
                (view, message, source, main, proxy) -> {
                    if (closed || !main || !owner.sameOrigin(source)) return;
                    Reply reply = null;
                    try {
                        JSONObject request = new JSONObject(message.getData());
                        reply = new Reply(proxy, request.getInt("id"));
                        handle(request.getString("method"), request.getJSONObject("args"), reply);
                    } catch (Exception e) { if (reply != null) reply.error(e); }
                });
        WebViewCompat.addDocumentStartJavaScript(web, script.toString(), Collections.singleton(origin));
    }

    private void handle(String method, JSONObject args, Reply reply) throws Exception {
        switch (method) {
            case "scanCode": activity.files().scan(reply::done); break;
            case "freeSpace": reply.done(new StatFs(activity.getNoBackupFilesDir().getPath()).getAvailableBytes()); break;
            case "network":
                ConnectivityManager cm = activity.getSystemService(ConnectivityManager.class);
                Network active = cm.getActiveNetwork();
                reply.done(active == null ? "none" : cm.isActiveNetworkMetered() ? "metered" : "wifi");
                break;
            case "notify":
                reply.done(new JSONObject().put("shown", Background.notify(activity, args.optString("title"),
                        args.optString("text"), args.optString("link"))));
                break;
            case "busy":
                JSONObject record = args.getJSONObject("record");
                activity.runOnUiThread(() -> activity.pageWork(record.toString()));
                reply.done(null);
                break;
            case "idle":
                activity.runOnUiThread(() -> activity.pageWork(null));
                reply.done(null);
                break;
            case "jobSent": reply.done(activity.jobSent()); break;
            case "wantsNotifications":
                activity.wantsNotifications(args.optString("why"), allowed -> reply.done(allowed));
                break;
            case "copyText": copyText(args.getString("text"), reply); break;
            case "pasteText": reply.done(pasteText()); break;
            case "theme": activity.systemColor(args.getString("color")); reply.done(null); break;
            case "layout": activity.deliverInsets(); reply.done(null); break;
            // The video door's YouTube player, in a WebView of its own under this page (PlayerHost).
            case "player": reply.done(activity.player().handle(args, reply.port)); break;
            // An online dictionary's own page of one word, in the site view (SiteActivity); one at a time.
            case "site":
                if (!activity.lookUpSite(args.optString("source"), args.optString("word"), reply::done))
                    throw new IllegalStateException("A dictionary's page is open already");
                break;
            // The app's translator: OPUS-MT's models in ONNX Runtime, in a process of its own (TranslatorService).
            case "translator":
                if (translator == null) translator = new Translator(activity);
                Reply asked = reply;
                translator.handle(args, () -> document, reply.page, new Translator.Answer() {
                    @Override public void done(Object value) { asked.done(value); }
                    @Override public void failed(TranslatorException e) { asked.failed(e); }
                });
                break;
            case "backgroundSync": reply.done(Background.choice(activity)); break;
            case "setBackgroundSync":
                String choice = args.getString("choice");
                if (!choice.equals("hourly-wifi") && !choice.equals("hourly-any") && !choice.equals("open-only"))
                    throw new IllegalArgumentException("Unknown background sync choice");
                Background.setChoice(activity, choice);
                reply.done(choice);
                break;
            case "saveUrl":
                String path = args.getString("path");
                if (!MainActivity.validPath(path)) throw new IOException("Choose a file of this Parseh server");
                streamUrl(activity.endpoint.origin + path, args.optString("name"), "", "", reply);
                break;
            case "begin": begin(args, reply); break;
            case "write": case "finish": case "abort":
                io.execute(() -> transferPart(method, args, reply));
                break;
            default: throw new IllegalArgumentException("Unknown Android bridge call");
        }
    }

    // Through the system clipboard directly, so the page learns when a long text did not fit.
    private void copyText(String text, Reply reply) throws Exception {
        ClipboardManager clipboard = activity.getSystemService(ClipboardManager.class);
        try {
            clipboard.setPrimaryClip(ClipData.newPlainText("Parseh", text));
        } catch (RuntimeException tooLarge) {
            throw new IOException("The system clipboard did not take this text (" + text.length() + " characters)");
        }
        String held = pasteText();
        if (held == null || !held.equals(text))
            throw new IOException("The system clipboard kept " + (held == null ? 0 : held.length()) + " of "
                    + text.length() + " characters");
        reply.done(true);
    }

    private String pasteText() {
        ClipData clip = activity.getSystemService(ClipboardManager.class).getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) return null;
        CharSequence text = clip.getItemAt(0).coerceToText(activity);
        return text == null || text.length() == 0 ? null : text.toString();
    }

    static String safeName(String raw) {
        String name = raw.replaceAll("[\\p{Cntrl}/\\\\]", "_").trim();
        return name.isEmpty() || name.equals(".") || name.equals("..") ? "file" : name;
    }
    private static String mime(String value) {
        String type = value.split(";", 2)[0].trim();
        return type.contains("/") && !type.contains("\n") && !type.contains("\r") ? type : "application/octet-stream";
    }
    private static class Transfer {
        OutputStream out;
        File file;
        boolean share;
        String type, text, name;
        int page;
        void discard() {
            if (out != null) try { out.close(); } catch (IOException ignored) {}
            if (file != null) {
                file.delete();
                file.getParentFile().delete();
            }
        }
    }

    private void begin(JSONObject args, Reply reply) throws Exception {
        String action = args.getString("action");
        Transfer t = new Transfer();
        t.name = safeName(args.optString("name", "file"));
        t.type = mime(args.optString("mime"));
        t.text = args.optString("text");
        t.page = reply.page;
        String token = UUID.randomUUID().toString();
        t.share = action.equals("share");
        if (!t.share && !action.equals("save")) throw new IOException("Unknown file action");
        io.execute(() -> {
            try {
                File dir = new File(new File(activity.getCacheDir(), t.share ? "shares" : "saves"), token);
                if (!dir.mkdirs()) throw new IOException("Could not prepare the file");
                t.file = new File(dir, t.share ? t.name : "blob");
                t.out = new FileOutputStream(t.file);
                transfers.put(token, t);
                reply.done(token);
            } catch (Exception e) { t.discard(); reply.error(e); }
        });
    }

    private OutputStream output(Uri uri) throws IOException {
        OutputStream out = activity.getContentResolver().openOutputStream(uri, "wt");
        if (out == null) throw new IOException("This destination could not be opened");
        return out;
    }

    private void transferPart(String method, JSONObject args, Reply reply) {
        String token = args.optString("token");
        Transfer t = transfers.get(token);
        try {
            if (t == null || t.page != reply.page) throw new IOException("The file is no longer open");
            if (method.equals("write")) {
                String data = args.getString("data");
                if (data.length() > 65536) throw new IOException("The file chunk was too large");
                t.out.write(Base64.decode(data, Base64.DEFAULT));
                reply.done(null);
                return;
            }
            transfers.remove(token);
            if (method.equals("abort")) { t.discard(); reply.done(null); return; }
            t.out.close();
            t.out = null;
            if (!t.share) {
                activity.runOnUiThread(() -> {
                    if (closed || document != reply.page) { t.discard(); return; }
                    activity.files().save(t.name, t.type, token,
                            uri -> writeBlob(t.file, uri, t.name, reply), null);
                });
            } else {
                Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".files", t.file);
                String shareType = t.type.startsWith("text/") ? "text/plain" : t.type;
                Intent share = new Intent(Intent.ACTION_SEND).setType(shareType).putExtra(Intent.EXTRA_STREAM, uri)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                share.setClipData(ClipData.newRawUri(t.name, uri));
                if (!t.text.isEmpty()) share.putExtra(Intent.EXTRA_TEXT, t.text);
                activity.runOnUiThread(() -> {
                    if (closed || document != reply.page) { t.discard(); return; }
                    try {
                        activity.startActivity(Intent.createChooser(share, null));
                        reply.done(new JSONObject().put("shared", true));
                    } catch (Exception e) { t.discard(); reply.error(e); }
                });
            }
        } catch (Exception e) {
            if (t != null && t.page == reply.page) { transfers.remove(token); t.discard(); }
            reply.error(e);
        }
    }

    void download(String url, String disposition, String type) {
        streamUrl(url, "", disposition, type, new Reply(null, 0));
    }

    private HttpURLConnection source(String url, String key) throws IOException {
        HttpURLConnection http = (HttpURLConnection) new URL(url).openConnection(java.net.Proxy.NO_PROXY);
        try {
            http.setInstanceFollowRedirects(false);
            http.setConnectTimeout(10000);
            http.setReadTimeout(120000);
            http.setRequestProperty("Cookie", "parseh_app_key=" + key);
            int code = http.getResponseCode();
            if (code != 200) throw new IOException("Download returned HTTP " + code);
            return http;
        } catch (IOException e) {
            http.disconnect();
            throw e;
        }
    }

    private void copy(InputStream input, long expected, Uri uri, String name, Reply reply) throws Exception {
        try (OutputStream dest = output(uri)) {
            byte[] buf = new byte[65536];
            long written = 0;
            int count;
            while ((count = input.read(buf)) != -1) {
                dest.write(buf, 0, count);
                written += count;
            }
            if (expected >= 0 && written != expected)
                throw new IOException("The entire file could not be saved");
        }
        reply.done(new JSONObject().put("saved", true).put("name", name).put("path", uri.toString()));
    }

    private void writeBlob(File file, Uri uri, String name, Reply reply) {
        streams.execute(() -> {
            try {
                if (uri == null) reply.done(new JSONObject().put("saved", false));
                else try (InputStream input = new FileInputStream(file)) {
                    copy(input, file.length(), uri, name, reply);
                }
            } catch (Exception e) { reply.error(e); }
            finally { file.delete(); file.getParentFile().delete(); }
        });
    }

    // Keep the current response and server lease so a large backup is generated just once.
    private void streamUrl(String url, String name, String disposition, String type, Reply reply) {
        if (!activity.sameOrigin(Uri.parse(url))) {
            reply.error(new IOException("Only this Parseh server can supply the file")); return;
        }
        Engine.Endpoint endpoint = activity.endpoint;
        String path = url.substring(endpoint.origin.length());
        if (!MainActivity.validPath(path)) { reply.error(new IOException("Invalid export path")); return; }
        Engine.Lease lease = Engine.connect(activity);
        streams.execute(() -> {
            try {
                HttpURLConnection http = source(url, endpoint.key);
                Runnable release = () -> { http.disconnect(); lease.close(); };
                String desc = http.getHeaderField("Content-Disposition");
                String actualMime = mime(http.getContentType() == null ? type : http.getContentType());
                String proposed = safeName(name.isEmpty() ? URLUtil.guessFileName(url, desc == null ? disposition : desc,
                        actualMime) : name);
                activity.runOnUiThread(() -> {
                    if (closed || document != reply.page) { release.run(); return; }
                    activity.files().save(proposed, actualMime, path, uri -> {
                        if (uri == null) {
                            release.run();
                            try { reply.done(new JSONObject().put("saved", false)); } catch (Exception e) { reply.error(e); }
                        } else streams.execute(() -> {
                            try (InputStream input = http.getInputStream()) {
                                copy(input, http.getContentLengthLong(), uri, proposed, reply);
                            } catch (Exception e) { reply.error(e); }
                            finally { release.run(); }
                        });
                    }, release);
                });
            } catch (Exception e) { lease.close(); reply.error(e); }
        });
    }

    // Android returned the document to a recreated Activity. Only a relative server path
    // or a private Blob token was stored, so a restarted engine always supplies its own key.
    void restoreExport(String sourceId, Uri uri) {
        Reply reply = new Reply(null, 0);
        if (!MainActivity.validPath(sourceId)) {
            try {
                String token = UUID.fromString(sourceId).toString();
                File dir = new File(new File(activity.getCacheDir(), "saves"), token);
                writeBlob(new File(dir, "blob"), uri, "", reply);
            } catch (IllegalArgumentException e) { reply.error(e); }
            return;
        }
        if (uri == null) return;
        Engine.Endpoint endpoint = activity.endpoint;
        Engine.Lease lease = Engine.connect(activity);
        streams.execute(() -> {
            HttpURLConnection http = null;
            try {
                http = source(endpoint.origin + sourceId, endpoint.key);
                try (InputStream input = http.getInputStream()) {
                    copy(input, http.getContentLengthLong(), uri, "", reply);
                }
            } catch (Exception e) { reply.error(e); }
            finally { if (http != null) http.disconnect(); lease.close(); }
        });
    }

    void nextDocument() {
        int page = ++document;
        io.execute(() -> transfers.values().removeIf(t -> {
            if (t.page >= page) return false;
            t.discard();
            return true;
        }));
    }
    void close() {
        closed = true;
        if (translator != null) translator.close();
        nextDocument();
        io.shutdown();
        streams.shutdown();
    }
}
