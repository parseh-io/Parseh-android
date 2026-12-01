// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.view.WindowManager;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/**
 * A chatbot's answer shared to Parseh: a file or a text. Each item goes to Parseh's door
 * POST /__answers/incoming, in order, and Parseh opens the page that its last answer names
 * (the page that waits for it, or the page that asks which one). The contract: Parseh's
 * docs/chatbot-round-trip.md, section 3.
 */
public final class AnswerActivity extends Activity {
    static final int LIMIT = 16 * 1024 * 1024;
    private static final int MAX_ITEMS = 20;
    private static final String DOOR = "/__answers/incoming";
    private static final ExecutorService RECEIVER = Executors.newSingleThreadExecutor();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private static final class Item {
        final String name, type;
        final byte[] bytes;
        Item(String name, String type, byte[] bytes) { this.name = name; this.type = type; this.bytes = bytes; }
    }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE);
        if (state != null) { finish(); return; }
        Intent intent = getIntent();
        RECEIVER.execute(() -> {
            List<String> messages = new ArrayList<>();
            String open = null;
            Engine.Lease lease = null;
            try {
                List<Item> items = read(intent, messages);
                if (!items.isEmpty()) {
                    Engine.Endpoint endpoint = Engine.current();
                    if (endpoint == null) {
                        // Parseh is not running: start it for this answer, as opening the app would.
                        lease = Engine.connect(this);
                        endpoint = lease.ready.get(120, TimeUnit.SECONDS);
                    }
                    for (Item item : items) {
                        String opens = give(endpoint, item, messages);
                        if (opens != null) open = opens;
                    }
                }
            } catch (Exception error) {
                messages.add(error instanceof IOException && error.getMessage() != null ? error.getMessage()
                        : "Parseh could not take this answer.");
            }
            String page = open;
            Engine.Lease held = lease;
            runOnUiThread(() -> {
                for (String message : messages)
                    Toast.makeText(getApplicationContext(), message, Toast.LENGTH_LONG).show();
                if (page != null) show(page);
                finish();
                // The page's own binding takes over the engine once it is on screen.
                if (held != null) MAIN.postDelayed(held::close, 15_000);
            });
        });
    }

    /** Parseh's page that waits for the answer, in Parseh's own window. */
    private void show(String path) {
        Intent open = new Intent(this, MainActivity.class)
                .setAction(Intent.ACTION_VIEW)
                .setData(new Uri.Builder().scheme("parseh-job").authority("answer").build())
                .putExtra("path", path)
                .putExtra("tap-key", Background.tapKey(this))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP
                        | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        startActivity(open);
    }

    /** One item to the door. Answers the path to open, or null with what went wrong added to messages. */
    static String give(Engine.Endpoint endpoint, Item item, List<String> messages) throws Exception {
        String path = DOOR + (item.name == null || item.name.isEmpty() ? ""
                : "?name=" + URLEncoder.encode(item.name, StandardCharsets.UTF_8.name()));
        JSONObject reply = endpoint.post(path, item.type, item.bytes, 60_000);
        int status = reply.getInt("status");
        String body = reply.getString("body");
        JSONObject answer = null;
        try { answer = new JSONObject(body); } catch (Exception plain) { /* a plain line */ }
        if (status == 200 && answer != null && answer.optBoolean("ok")) {
            String open = answer.optString("open");
            if (MainActivity.validPath(open)) return open;
            messages.add("Parseh kept the answer but did not say which page to open.");
            return null;
        }
        String said = answer != null ? answer.optString("error").trim() : body.trim();
        if (said.isEmpty()) said = "Parseh could not take this answer (HTTP " + status + ").";
        messages.add(said);
        return null;
    }

    @SuppressWarnings("deprecation")
    private List<Item> read(Intent intent, List<String> messages) throws IOException {
        List<Item> items = new ArrayList<>();
        String action = intent.getAction();
        List<Uri> streams = new ArrayList<>();
        if (Intent.ACTION_SEND.equals(action)) {
            Uri stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (stream != null) streams.add(stream);
        } else if (Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            ArrayList<Uri> many = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (many != null) streams.addAll(many);
        } else {
            throw new IOException("Share a chatbot's answer to Parseh.");
        }
        if (streams.isEmpty()) {
            CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if (text == null || text.toString().trim().isEmpty()) throw new IOException("The shared answer is empty.");
            byte[] bytes = text.toString().getBytes(StandardCharsets.UTF_8);
            if (bytes.length > LIMIT) throw new IOException(tooLarge(bytes.length));
            CharSequence subject = intent.getCharSequenceExtra(Intent.EXTRA_SUBJECT);
            items.add(new Item(subject == null ? null : subject.toString().trim(), "text/plain", bytes));
            return items;
        }
        for (int i = 0; i < Math.min(MAX_ITEMS, streams.size()); i++) {
            try {
                items.add(file(streams.get(i), intent.getType()));
            } catch (IOException error) {
                messages.add(error.getMessage());
            }
        }
        if (streams.size() > MAX_ITEMS) messages.add("Only the first " + MAX_ITEMS + " shared files were taken.");
        return items;
    }

    private Item file(Uri uri, String sharedType) throws IOException {
        if (uri == null || !ContentResolver.SCHEME_CONTENT.equals(uri.getScheme()))
            throw new IOException("Parseh takes a shared file only from another app.");
        ContentResolver resolver = getContentResolver();
        String name = null;
        try (Cursor details = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE},
                null, null, null)) {
            if (details != null && details.moveToFirst()) {
                if (!details.isNull(0)) name = details.getString(0);
                if (!details.isNull(1) && details.getLong(1) > LIMIT) throw new IOException(tooLarge(details.getLong(1)));
            }
        } catch (IllegalArgumentException | SecurityException ignored) {
            // Stream-only providers can omit OpenableColumns. The copy enforces the same limit.
        }
        String type = resolver.getType(uri);
        if (type == null) type = sharedType;
        try (InputStream input = resolver.openInputStream(uri);
             ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            if (input == null) throw new IOException("Could not open the shared file.");
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) {
                bytes.write(buffer, 0, count);
                if (bytes.size() > LIMIT) throw new IOException(tooLarge(bytes.size()));
            }
            return new Item(name, doorType(type, name), bytes.toByteArray());
        }
    }

    /** The door's Content-Type: its own text and JSON types; any other text as plain text. */
    static String doorType(String type, String name) {
        String t = type == null ? "" : type.split(";", 2)[0].trim().toLowerCase(Locale.ROOT);
        String n = name == null ? "" : name.toLowerCase(Locale.ROOT);
        if (t.equals("application/json") || t.equals("text/json") || n.endsWith(".json")) return "application/json";
        if (t.equals("text/markdown") || t.equals("text/x-markdown") || n.endsWith(".md")) return "text/markdown";
        if (t.startsWith("text/") || n.endsWith(".txt")) return "text/plain";
        // Parseh reads the bytes and answers in words when they are not text.
        return t.isEmpty() || t.equals("application/octet-stream") ? "application/octet-stream" : t;
    }

    private static String tooLarge(long bytes) {
        return String.format(Locale.ROOT, "This answer is %.1f MB; Parseh takes at most %d MB.",
                bytes / 1048576.0, LIMIT >> 20);
    }
}
