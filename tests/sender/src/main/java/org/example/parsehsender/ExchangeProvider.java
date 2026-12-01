// SPDX-License-Identifier: GPL-3.0-or-later
package org.example.parsehsender;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

public final class ExchangeProvider extends ContentProvider {
    static final String MIME = "application/vnd.parseh.later+json";
    @Override public boolean onCreate() { return true; }
    @Override public String getType(Uri uri) {
        if (!answer(uri)) return MIME;
        String name = uri.getLastPathSegment();
        if (name.endsWith(".json")) return "application/json";
        if (name.endsWith(".md")) return "text/markdown";
        if (name.endsWith(".txt")) return "text/plain";
        return "application/octet-stream";
    }

    // A chatbot's answer the test placed in cache/answers/ (content://…/answers/<name>).
    static boolean answer(Uri uri) {
        return uri.getPathSegments().size() == 2 && "answers".equals(uri.getPathSegments().get(0));
    }

    private File file(Uri uri) {
        String name = uri.getLastPathSegment();
        if (answer(uri)) {
            if (name == null || !name.matches("[A-Za-z0-9._ -]{1,80}")) throw new IllegalArgumentException("Unknown answer");
            return new File(new File(getContext().getCacheDir(), "answers"), name);
        }
        if (name == null || !name.matches("[0-9a-f-]{36}\\.parseh-later\\.json")) {
            throw new IllegalArgumentException("Unknown fixture");
        }
        return new File(getContext().getCacheDir(), name);
    }
    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException("Read only");
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri uri, String[] columns, String selection, String[] args, String order) {
        File file = file(uri);
        if (columns == null) columns = new String[]{ OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE };
        MatrixCursor result = new MatrixCursor(columns);
        MatrixCursor.RowBuilder row = result.newRow();
        for (String column : columns) {
            if (OpenableColumns.DISPLAY_NAME.equals(column)) row.add(file.getName());
            else if (OpenableColumns.SIZE.equals(column)) row.add(file.length());
            else row.add(null);
        }
        return result;
    }
    @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues values, String where, String[] args) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String where, String[] args) { throw new UnsupportedOperationException(); }
}
