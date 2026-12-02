// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.ActivityManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.os.Handler;
import android.os.Looper;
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
    static final String SHOW_COMPUTERS = "io.parseh.app.SHOW_COMPUTERS";
    /** Sent by the visible activity: stay alive in a quiet foreground service while the task is in recents. */
    static final String KEEP = "io.parseh.app.KEEP";
    /** The ready card's Close action. */
    static final String CLOSE = "io.parseh.app.CLOSE";
    static final long IDLE_GRACE_MS = 30_000;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final CompletableFuture<Bundle> startup = new CompletableFuture<>();
    private boolean starting;
    private final Object syncLock = new Object();
    private CompletableFuture<Void> inFlight;
    private boolean hourlySweep;
    private long finishedThrough;
    private EngineWork work;
    private PyObject engine;
    private final IEngine.Stub binder = new IEngine.Stub() {
        @Override public boolean isReady() { return startup.isDone(); }
        @Override public Bundle ready() { return startup.join(); }

        @Override public void setUiVisible(boolean visible) {
            main.post(() -> work.setVisible(visible));
        }

        @Override public void pageWork(String record) {
            main.post(() -> work.pageWork(record));
        }

        @Override public void finishBackgroundSession(long workerId, boolean allowContinuation) {
            synchronized (syncLock) {
                finishedThrough = Math.max(finishedThrough, workerId);
                main.post(() -> work.finishWorker(workerId, allowContinuation));
            }
        }

        @Override public void syncNow(String backgroundChoice, long workerId) {
            if (startup.join().containsKey("error")) throw new IllegalStateException("Parseh is unavailable");
            CompletableFuture<Void> sweep;
            boolean owner;
            synchronized (syncLock) {
                if (workerId != 0 && (workerId <= finishedThrough || !work.networkAvailable(backgroundChoice))) return;
                owner = inFlight == null;
                if (owner) {
                    inFlight = new CompletableFuture<>();
                    hourlySweep = workerId != 0;
                    main.post(() -> work.beginSync());
                }
                if (workerId != 0) {
                    boolean constrained = hourlySweep;
                    main.post(() -> work.attachWorker(workerId, constrained ? backgroundChoice : null));
                }
                sweep = inFlight;
            }
            if (!owner) {
                // A returning Activity doesn't need to wait. An hourly worker needs the result before announcing.
                if (workerId != 0) sweep.join();
                return;
            }
            try {
                engine.callAttr("sync_once");
                sweep.complete(null);
            } catch (RuntimeException error) {
                sweep.completeExceptionally(error);
                throw error;
            } finally {
                synchronized (syncLock) {
                    inFlight = null;
                    main.post(() -> work.endSync());
                }
            }
        }
    };

    @Override public void onCreate() {
        super.onCreate();
        Timing.processStarted("engine");
        Timing.mark("service-create");
        work = new EngineWork(this, main);
        BuildProcess.attach(this);
    }

    private void start(String identity) {
        Bundle result = new Bundle();
        try {
            Timing.mark("python-start");
            if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
            engine = Python.getInstance().getModule("android_engine");
            File home = getNoBackupFilesDir();
            Timing.mark("python-started");
            if (BuildConfig.DEBUG) engine.callAttr("measure", home.getPath());
            Python.getInstance().getModule("android_models").callAttr("setup", getApplicationInfo().sourceDir, home.getPath());
            Timing.mark("models-ready");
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
                    Timing.mark("install");
                    engine.callAttr("prepare", archive.getPath(), home.getPath());
                    Timing.mark("installed");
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
        if (!result.containsKey("error"))
            main.post(() -> work.ready(new Engine.Endpoint(result)));
    }

    @Override public IBinder onBind(Intent intent) {
        if (!starting) {
            starting = true;
            work.notificationKey = intent.getStringExtra("notificationKey");
            new Thread(() -> start(intent.getStringExtra("identity")), "Parseh startup").start();
        }
        return binder;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (KEEP.equals(action)) {
            work.keep();
        } else if (CLOSE.equals(action)) {
            work.endKeep();
            // Closing from the card is the same as swiping Parseh away from recent apps.
            for (ActivityManager.AppTask task : getSystemService(ActivityManager.class).getAppTasks()) {
                try { task.finishAndRemoveTask(); } catch (IllegalArgumentException gone) { /* already removed */ }
            }
        } else {
            work.onStarted(startId);
        }
        return START_NOT_STICKY;
    }

    @Override public void onTaskRemoved(Intent root) {
        // Review later's inbox runs in a task of its own; only Parseh's main task holds the session.
        android.content.ComponentName target = root == null ? null : root.getComponent();
        if (target == null || MainActivity.class.getName().equals(target.getClassName())) work.endKeep();
        super.onTaskRemoved(root);
    }

    @Override public void onTimeout(int startId, int type) {
        work.timedOut();
        // stopSelf alone does not destroy a service which still has a worker or grace binding.
        android.os.Process.killProcess(android.os.Process.myPid());
    }

    @Override public void onDestroy() {
        work.close();
        super.onDestroy();
        // CPython, the listener, and all upstream-owned scheduler threads live in :engine alone.
        android.os.Process.killProcess(android.os.Process.myPid());
    }
}
