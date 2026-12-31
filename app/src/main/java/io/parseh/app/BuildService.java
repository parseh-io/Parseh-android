// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.os.Process;
import android.os.RemoteException;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Runs in ":build", with a Python of its own: Parseh's long tools, one at a time (BuildProcess calls it). */
public final class BuildService extends Service {
    private final Object one = new Object();
    private IBinder heard;
    private final IBuild.Stub binder = new IBuild.Stub() {
        @Override public String run(String script, String argvJson, String cwd, IBinder engine) {
            endWith(engine);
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

    /**
     * No build outlives the engine that asked for it. The next engine finds the work unfinished and starts it again; a
     * build still going then would write the same files beside it. Android tells of the engine's end on a thread of its
     * own, so a tool that holds this process's Python does not delay it.
     */
    private synchronized void endWith(IBinder engine) {
        if (engine == heard) return;
        try {
            engine.linkToDeath(() -> Process.killProcess(Process.myPid()), 0);
            heard = engine;
        } catch (RemoteException gone) {
            Process.killProcess(Process.myPid());
        }
    }

    @Override public void onCreate() {
        super.onCreate();
        Timing.processStarted("build");
    }

    @Override public IBinder onBind(Intent intent) { return binder; }
}
