package io.parseh.app;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.view.WindowManager;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class InboxActivity extends Activity {
    private static final String MIME = "application/vnd.parseh.later+json";
    private static final String QUEUED = "Saved for Review later; Parseh adds it when it next opens";
    private static final String TOO_LARGE = "This Review later file is larger than 2 MB.";
    private static final int LIMIT = 2 * 1024 * 1024;
    private static final int MAX_FILES = 20;
    private static final ExecutorService RECEIVER = Executors.newSingleThreadExecutor();

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE);
        if (state != null) { finish(); return; }
        Intent intent = getIntent();
        RECEIVER.execute(() -> {
            List<String> messages = new ArrayList<>();
            try {
                receive(intent, messages);
            } catch (Exception error) {
                messages.add(reason(error));
            }
            runOnUiThread(() -> {
                for (String message : messages) {
                    Toast.makeText(getApplicationContext(), message, Toast.LENGTH_LONG).show();
                }
                finish();
            });
        });
    }

    @SuppressWarnings("deprecation")
    private void receive(Intent intent, List<String> messages) throws Exception {
        String action = intent.getAction();
        if (!MIME.equalsIgnoreCase(intent.resolveType(getContentResolver())) || !(Intent.ACTION_SEND.equals(action)
                || Intent.ACTION_SEND_MULTIPLE.equals(action) || Intent.ACTION_VIEW.equals(action))) {
            throw new IOException("Choose a Review later exchange file.");
        }
        File folder = Engine.inbox(this);
        Files.createDirectories(folder.toPath());
        Set<String> names = new LinkedHashSet<>();
        List<Uri> streams = new ArrayList<>();
        if (Intent.ACTION_VIEW.equals(action)) {
            if (intent.getData() != null) streams.add(intent.getData());
        } else if (Intent.ACTION_SEND.equals(action)) {
            Uri stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (stream != null) streams.add(stream);
        } else {
            ArrayList<Uri> many = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (many != null) streams.addAll(many);
        }
        if (streams.isEmpty()) {
            CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if (text == null || text.length() == 0 || text.charAt(0) != '{') {
                throw new IOException("Choose a Review later exchange file.");
            }
            if (text.length() > LIMIT) throw new IOException(TOO_LARGE);
            byte[] bytes = text.toString().getBytes(StandardCharsets.UTF_8);
            if (bytes.length > LIMIT) throw new IOException(TOO_LARGE);
            names.add(store(folder, new ByteArrayInputStream(bytes)));
        } else {
            for (int i = 0; i < Math.min(MAX_FILES, streams.size()); i++) {
                try {
                    names.add(copy(folder, streams.get(i)));
                } catch (Exception error) {
                    messages.add(reason(error));
                }
            }
            if (streams.size() > MAX_FILES) messages.add("Only the first 20 Review later files were received.");
        }
        if (names.isEmpty()) return;
        Engine.Endpoint endpoint = Engine.current();
        if (endpoint == null) {
            messages.add(QUEUED);
            return;
        }
        try {
            JSONObject answer = endpoint.request("/__later/inbox", new JSONObject());
            JSONArray files = answer.getJSONArray("files");
            for (int i = 0; i < files.length(); i++) {
                JSONObject file = files.getJSONObject(i);
                if (!names.remove(file.getString("name"))) continue;
                if (!file.optBoolean("ok")) {
                    messages.add(file.getString("error"));
                    continue;
                }
                JSONObject source = file.optJSONObject("source");
                String who = source == null ? "" : source.optString("name");
                int added = file.getInt("added");
                String count = added > 0 ? "Added to Review later: " + added
                        : "Already in Review later: " + file.getInt("ignored");
                messages.add(count + (who.isEmpty() ? "" : " from " + who));
            }
        } catch (Exception unavailable) {
            // The engine may have stopped since current(), or consumed the files before the reply.
        }
        if (!names.isEmpty()) {
            boolean queued = false;
            boolean consumed = false;
            for (String name : names) {
                queued |= new File(folder, name).exists();
                File why = new File(new File(folder, "refused"), name + ".why.txt");
                if (why.isFile()) {
                    messages.add(new String(Files.readAllBytes(why.toPath()), StandardCharsets.UTF_8).trim());
                } else if (!new File(folder, name).exists()) {
                    consumed = true;
                }
            }
            if (queued) messages.add(QUEUED);
            if (consumed) messages.add("Shared with Review later.");
        }
    }

    private String copy(File folder, Uri uri) throws IOException {
        if (uri == null || !ContentResolver.SCHEME_CONTENT.equals(uri.getScheme())) {
            throw new IOException("Choose a file from Android's file picker.");
        }
        ContentResolver resolver = getContentResolver();
        try (Cursor details = resolver.query(uri, new String[]{OpenableColumns.SIZE}, null, null, null)) {
            if (details != null && details.moveToFirst() && !details.isNull(0) && details.getLong(0) > LIMIT) {
                throw new IOException(TOO_LARGE);
            }
        } catch (IllegalArgumentException ignored) {
            // Stream-only providers can omit OpenableColumns. The copy enforces the same limit.
        }
        try (InputStream input = resolver.openInputStream(uri)) {
            if (input == null) throw new IOException("Could not open the shared file.");
            return store(folder, input);
        }
    }

    private String store(File folder, InputStream input) throws IOException {
        String name = UUID.randomUUID() + ".parseh-later.json";
        File whole = new File(folder, name);
        File part = new File(folder, name + ".part");
        try {
            try (FileOutputStream file = new FileOutputStream(part)) {
                byte[] buffer = new byte[16 * 1024];
                int total = 0;
                int count;
                while ((count = input.read(buffer, 0, Math.min(buffer.length, LIMIT + 1 - total))) != -1) {
                    total += count;
                    if (total > LIMIT) throw new IOException(TOO_LARGE);
                    file.write(buffer, 0, count);
                }
                file.getFD().sync();
            }
            Files.move(part.toPath(), whole.toPath(), StandardCopyOption.ATOMIC_MOVE);
            return name;
        } finally {
            Files.deleteIfExists(part.toPath());
        }
    }

    private static String reason(Exception error) {
        if (error instanceof IOException && error.getMessage() != null) return error.getMessage();
        return "Could not read the shared Review later file.";
    }
}
