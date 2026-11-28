// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.provider.Settings;
import android.util.Base64;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.security.SecureRandom;
import java.util.concurrent.CompletableFuture;

public final class EngineService extends Service {
    private final CompletableFuture<Bundle> startup = new CompletableFuture<>();
    private PyObject engine;
    private final IEngine.Stub binder = new IEngine.Stub() {
        @Override public Bundle ready() { return startup.join(); }

        @Override public synchronized void syncNow() {
            if (startup.join().containsKey("error")) throw new IllegalStateException("Parseh is unavailable");
            engine.callAttr("sync_once");
        }
    };

    private void start(String identity) {
        Bundle result = new Bundle();
        try {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
            engine = Python.getInstance().getModule("android_engine");
            File home = getNoBackupFilesDir();
            Python.getInstance().getModule("android_models").callAttr("setup", getApplicationInfo().sourceDir, home.getPath());
            long updated = getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime;
            var stamp = getSharedPreferences("engine-install", Context.MODE_PRIVATE);
            if (updated != stamp.getLong("updated", -1) || !new File(home, "parseh/.parseh-release.json").isFile()) {
                File archive = new File(getCacheDir(), "installation.zip");
                try {
                    try (InputStream input = getAssets().open("parseh.zip");
                         FileOutputStream output = new FileOutputStream(archive)) {
                        byte[] bytes = new byte[65536];
                        int count;
                        while ((count = input.read(bytes)) != -1) output.write(bytes, 0, count);
                    }
                    engine.callAttr("prepare", archive.getPath(), home.getPath());
                    if (!stamp.edit().putLong("updated", updated).commit())
                        throw new IllegalStateException("Could not save the installation state");
                } finally {
                    archive.delete();
                }
            }
            byte[] bytes = new byte[32];
            new SecureRandom().nextBytes(bytes);
            String key = Base64.encodeToString(bytes, Base64.URL_SAFE | Base64.NO_PADDING | Base64.NO_WRAP);
            String name = Settings.Global.getString(getContentResolver(), Settings.Global.DEVICE_NAME);
            String origin = engine.callAttr("launch", home.getPath(), identity,
                    name == null || name.trim().isEmpty() ? Build.MODEL : name, Engine.inbox(this).getPath(), key).toString();
            result.putString("origin", origin);
            result.putString("key", key);
        } catch (Exception e) {
            result.putString("error", e.toString());
            android.util.Log.e("Parseh", "Startup failed", e);
        }
        startup.complete(result);
    }

    @Override public IBinder onBind(Intent intent) {
        new Thread(() -> start(intent.getStringExtra("identity")), "Parseh startup").start();
        return binder;
    }

    @Override public void onDestroy() {
        super.onDestroy();
        // CPython, the listener, and all upstream-owned scheduler threads live in :engine alone.
        android.os.Process.killProcess(android.os.Process.myPid());
    }
}
