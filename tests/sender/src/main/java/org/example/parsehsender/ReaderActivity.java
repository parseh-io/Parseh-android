// SPDX-License-Identifier: GPL-3.0-or-later
package org.example.parsehsender;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.TextView;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.UUID;
import org.json.JSONArray;
import org.json.JSONObject;

public final class ReaderActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        TextView page = new TextView(this);
        page.setText("Example Reader");
        setContentView(page);
        String scenario = getIntent().getStringExtra("scenario");
        String text = getIntent().getStringExtra("text");
        if (state == null && scenario != null) {
            page.postDelayed(() -> {
                if (scenario.equals("split")) {
                    Intent other = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                            .setClassName("io.parseh.app", "io.parseh.app.MainActivity")
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT);
                    startActivity(other);
                } else if (scenario.startsWith("answer")) {
                    answer(scenario, getIntent().getStringExtra("files"));
                } else {
                    share(scenario, text);
                }
            }, 500);
        }
    }

    private Uri exchange(String text, boolean invalid) throws Exception {
        JSONObject source = new JSONObject().put("id", getPackageName()).put("name", "Example Reader");
        JSONObject entry = new JSONObject().put("key", text).put("lang", "en").put("text", text);
        JSONObject body = new JSONObject().put("format", invalid ? "other" : "parseh-later").put("version", 1)
                .put("source", source).put("entries", new JSONArray().put(entry));
        String name = UUID.randomUUID() + ".parseh-later.json";
        Files.write(new File(getCacheDir(), name).toPath(), body.toString().getBytes(StandardCharsets.UTF_8));
        return Uri.parse("content://org.example.parsehsender.exchange/" + name);
    }

    /** A chatbot's answer shared to Parseh: files from cache/answers/, or the text of one as EXTRA_TEXT. */
    private void answer(String scenario, String names) {
        try {
            String[] files = names.split(",");
            Intent send = new Intent(Intent.ACTION_SEND).setPackage("io.parseh.app");
            if (scenario.equals("answer-text")) {
                String text = new String(Files.readAllBytes(new File(new File(getCacheDir(), "answers"), files[0]).toPath()),
                        StandardCharsets.UTF_8);
                send.setType("text/plain").putExtra(Intent.EXTRA_TEXT, text);
            } else {
                ArrayList<Uri> uris = new ArrayList<>();
                for (String name : files) uris.add(Uri.parse("content://org.example.parsehsender.exchange/answers/" + name));
                ClipData clip = ClipData.newRawUri("Answer", uris.get(0));
                for (int i = 1; i < uris.size(); i++) clip.addItem(new ClipData.Item(uris.get(i)));
                String type = getContentResolver().getType(uris.get(0));
                if (uris.size() == 1) send.setType(type).putExtra(Intent.EXTRA_STREAM, uris.get(0));
                else send.setAction(Intent.ACTION_SEND_MULTIPLE).setType(type).putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris);
                send.setClipData(clip);
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            }
            startActivity(send);
        } catch (Exception e) {
            throw new IllegalStateException("Could not share the answer", e);
        }
    }

    private void share(String scenario, String text) {
        try {
            Uri uri = exchange(text, scenario.equals("refused"));
            Intent send = new Intent(Intent.ACTION_SEND).setType(ExchangeProvider.MIME);
            ClipData clip = ClipData.newRawUri("Review later exchange", uri);
            if (scenario.equals("view")) {
                send.setAction(Intent.ACTION_VIEW).setDataAndType(uri, ExchangeProvider.MIME);
            } else if (scenario.equals("multiple")) {
                ArrayList<Uri> files = new ArrayList<>();
                files.add(uri);
                files.add(exchange(text + "-second", false));
                clip.addItem(new ClipData.Item(files.get(1)));
                send.setAction(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, files);
            } else {
                send.putExtra(Intent.EXTRA_STREAM, uri);
            }
            send.setPackage("io.parseh.app").setClipData(clip);
            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(send);
        } catch (Exception e) {
            throw new IllegalStateException("Could not send Review later exchange", e);
        }
    }
}
