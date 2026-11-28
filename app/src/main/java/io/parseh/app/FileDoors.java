// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient.FileChooserParams;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.FileProvider;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.function.Consumer;

final class FileDoors {
    private final MainActivity activity;
    private final ActivityResultLauncher<Intent> open, save, takePhoto;
    private final ActivityResultLauncher<ScanOptions> scan;
    private Consumer<String> scanned;
    private ValueCallback<Uri[]> picked;
    private Consumer<Uri> saved;
    private String saveSource;
    private Runnable releaseSource;
    private Uri image;
    private File photo;
    // While a native sheet covers this activity, its originating page is still in use.
    private Engine.Lease pickingLease, savingLease, scanningLease;

    FileDoors(MainActivity owner, android.os.Bundle state) {
        activity = owner;
        if (state != null) saveSource = state.getString("exportSource");
        open = owner.registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> {
            ArrayList<Uri> uris = new ArrayList<>();
            Intent data = result.getData();
            if (result.getResultCode() == Activity.RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    ClipData items = data.getClipData();
                    for (int i = 0; i < items.getItemCount(); i++) addDocument(uris, items.getItemAt(i).getUri());
                } else addDocument(uris, data.getData());
            }
            finishPick(uris.isEmpty() ? null : uris.toArray(new Uri[0]));
        });
        takePhoto = owner.registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> {
            boolean ok = result.getResultCode() == Activity.RESULT_OK && photo != null && photo.length() > 0;
            if (image != null) activity.revokeUriPermission(image, Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            if (!ok && photo != null) photo.delete();
            Uri uri = image;
            image = null;
            photo = null;
            finishPick(ok ? new Uri[]{uri} : null);
        });
        save = owner.registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> {
            Intent data = result.getData();
            Uri uri = result.getResultCode() == Activity.RESULT_OK && data != null ? data.getData() : null;
            finishSave(documentUri(uri) ? uri : null);
        });
        scan = owner.registerForActivityResult(new ScanContract(), result -> finishScan(result.getContents()));
    }

    private boolean documentUri(Uri uri) {
        return uri != null && "content".equals(uri.getScheme())
                && !(activity.getPackageName() + ".files").equals(uri.getAuthority());
    }
    private void addDocument(ArrayList<Uri> list, Uri uri) {
        if (documentUri(uri) && !list.contains(uri)) list.add(uri);
    }
    private void finishPick(Uri[] files) {
        ValueCallback<Uri[]> reply = picked;
        picked = null;
        if (reply != null) activity.afterConnect(() -> reply.onReceiveValue(files));
        if (pickingLease != null) pickingLease.close();
        pickingLease = null;
    }
    private void finishSave(Uri uri) {
        Consumer<Uri> reply = saved;
        String source = saveSource;
        saved = null;
        saveSource = null;
        releaseSource = null;
        if (reply != null) reply.accept(uri);
        else if (source != null) activity.restoreExport(source, uri);
        if (savingLease != null) savingLease.close();
        savingLease = null;
    }
    private void finishScan(String value) {
        Consumer<String> reply = scanned;
        scanned = null;
        if (reply != null) reply.accept(value);
        if (scanningLease != null) scanningLease.close();
        scanningLease = null;
    }
    void saveState(android.os.Bundle state) {
        if (saveSource != null) state.putString("exportSource", saveSource);
    }
    void save(String name, String mime, String source, Consumer<Uri> reply, Runnable release) {
        if (saveSource != null) { reply.accept(null); return; }
        saved = reply;
        saveSource = source;
        releaseSource = release;
        savingLease = Engine.connect(activity);
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(mime).putExtra(Intent.EXTRA_TITLE, name);
        try { save.launch(i); }
        catch (ActivityNotFoundException | SecurityException e) { finishSave(null); }
    }
    void scan(Consumer<String> reply) {
        if (scanned != null) { reply.accept(null); return; }
        scanned = reply;
        scanningLease = Engine.connect(activity);
        activity.camera(() -> {
            try {
                scan.launch(new ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                        .setOrientationLocked(false).setBeepEnabled(false)
                        .setPrompt("Scan the pairing code on your computer"));
            } catch (ActivityNotFoundException | SecurityException e) { finishScan(null); }
        }, () -> finishScan(null));
    }

    boolean pick(ValueCallback<Uri[]> reply, FileChooserParams params) {
        if (picked != null) { reply.onReceiveValue(null); return true; }
        picked = reply;
        pickingLease = Engine.connect(activity);
        LinkedHashSet<String> types = new LinkedHashSet<>();
        boolean picture = false;
        for (String group : params.getAcceptTypes()) {
            if (group == null) continue;
            for (String entry : group.split(",")) {
                String type = entry.trim().toLowerCase(Locale.ROOT);
                if (type.startsWith(".")) {
                    type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(type.substring(1));
                    if (type == null) type = "*/*";
                }
                if (type.contains("/")) types.add(type);
                if (type.startsWith("image/")) picture = true;
            }
        }
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(types.size() == 1 ? types.iterator().next() : "*/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
        if (types.size() > 1 && !types.contains("*/*"))
            intent.putExtra(Intent.EXTRA_MIME_TYPES, types.toArray(new String[0]));
        Runnable choose = () -> {
            try { open.launch(intent); }
            catch (ActivityNotFoundException | SecurityException e) { finishPick(null); }
        };
        if (picture && params.isCaptureEnabled()) capture();
        else if (picture) {
            new AlertDialog.Builder(activity).setItems(new String[]{"Choose from device", "Take a photo"},
                    (d, item) -> { if (item == 0) choose.run(); else capture(); })
                    .setOnCancelListener(d -> finishPick(null)).show();
        } else choose.run();
        return true;
    }
    private void capture() {
        activity.camera(() -> {
            File dir = new File(activity.getCacheDir(), "camera");
            dir.mkdirs();
            try {
                photo = File.createTempFile("photo-", ".jpg", dir);
                image = FileProvider.getUriForFile(activity, activity.getPackageName() + ".files", photo);
                Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, image)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                i.setClipData(ClipData.newRawUri("photo", image));
                takePhoto.launch(i);
            } catch (IOException | ActivityNotFoundException | SecurityException e) {
                if (photo != null) photo.delete();
                image = null;
                photo = null;
                finishPick(null);
            }
        }, () -> finishPick(null));
    }
    void clear() {
        if (picked != null) picked.onReceiveValue(null);
        picked = null;
        if (pickingLease != null) pickingLease.close();
        pickingLease = null;
        // Android can return the document to a new Activity with a new WebView.
        // Keep only the relative export path or staged Blob token for that result.
        if (releaseSource != null) releaseSource.run();
        saved = null;
        releaseSource = null;
        if (savingLease != null) savingLease.close();
        savingLease = null;
        finishScan(null);
    }
}
