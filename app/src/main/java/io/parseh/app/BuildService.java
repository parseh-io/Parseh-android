// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.os.Process;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Runs in ":build", with a Python of its own: Parseh's long tools, one at a time (BuildProcess calls it). */
public final class BuildService extends Service {
    private final Object one = new Object();
    private final IBuild.Stub binder = new IBuild.Stub() {
        @Override public String run(String script, String argvJson, String cwd) {
            synchronized (one) {
                // Below the engine and the page: a build on a device with two cores leaves them their turn.
                Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
                if (!Python.isStarted()) {
                    Timing.mark("build-python-start");
                    Python.start(new AndroidPlatform(BuildService.this));
                    Python.getInstance().getModule("android_models").callAttr("setup",
                            getApplicationInfo().sourceDir, getNoBackupFilesDir().getPath());
                    Timing.mark("build-python-started");
                }
                return Python.getInstance().getModule("android_build").callAttr("run",
                        getNoBackupFilesDir().getPath(), script, argvJson, cwd == null ? "" : cwd).toString();
            }
        }
        @Override public int pid() { return Process.myPid(); }
    };

    @Override public void onCreate() {
        super.onCreate();
        Timing.processStarted("build");
    }

    @Override public IBinder onBind(Intent intent) { return binder; }
}
