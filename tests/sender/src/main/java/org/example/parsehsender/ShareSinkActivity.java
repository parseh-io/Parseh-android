// SPDX-License-Identifier: GPL-3.0-or-later
package org.example.parsehsender;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

/** Read a small acceptance fixture as an ordinary third-party recipient. */
public final class ShareSinkActivity extends Activity {
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        TextView status = new TextView(this);
        setContentView(status);
        try {
            Intent intent = getIntent();
            Uri uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            JSONObject result = new JSONObject().put("action", intent.getAction())
                    .put("authority", uri.getAuthority()).put("mime", intent.getType())
                    .put("caption", intent.getStringExtra(Intent.EXTRA_TEXT));
            try (Cursor row = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME},
                        null, null, null);
                 InputStream input = getContentResolver().openInputStream(uri)) {
                if (row == null || !row.moveToFirst() || input == null) throw new IllegalStateException("Missing shared file");
                result.put("name", row.getString(0));
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] part = new byte[1024];
                int count;
                while ((count = input.read(part)) != -1) {
                    if (bytes.size() + count > 16384) throw new IllegalArgumentException("Fixture exceeds 16 KB");
                    bytes.write(part, 0, count);
                }
                result.put("content", bytes.toString("UTF-8"));
            }
            try (FileOutputStream output = openFileOutput("shared-observation.json", MODE_PRIVATE)) {
                output.write(result.toString().getBytes(StandardCharsets.UTF_8));
            }
            status.setText("Read shared file");
        } catch (Exception e) {
            status.setText(e.toString());
        }
    }
}
