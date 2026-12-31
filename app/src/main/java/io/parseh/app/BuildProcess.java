// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Binder;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Process;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.json.JSONObject;

/**
 * Parseh's long tools in a second process (a0.7.5, P2.2b): Parseh's lib/inproc.py calls
 * {@code BuildProcess.run(script, argvJson, cwd, timeoutMs)} from the engine's Python, and the tool runs in
 * ":build" with a Python of its own (BuildService), so the engine's server keeps answering the pages meanwhile.
 * Answers {"returncode", "stdout", "stderr"} as JSON and blocks only the calling thread. The process stays
 * between the builds of one import and goes after a minute without one. It goes at once when the engine ends, also
 * when Android kills the engine and no code of ours runs there: the build holds ENGINE and hears of its end.
 */
public final class BuildProcess {
    private BuildProcess() {}
    private static final long KEEP_MS = 60_000;
    private static final long CONNECT_MS = 30_000;
    private static final IBinder ENGINE = new Binder();
    private static Context context;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ExecutorService CALLS = Executors.newCachedThreadPool();
    private static ServiceConnection connection;
    private static CompletableFuture<IBuild> bound;
    private static int running;
    private static final Runnable RELEASE = BuildProcess::release;

    /** The engine's service, at its start. */
    static synchronized void attach(Context ctx) { context = ctx.getApplicationContext(); }

    public static String run(String script, String argvJson, String cwd, long timeoutMs) {
        IBuild build;
        synchronized (BuildProcess.class) {
            if (context == null) return answer(-1, "", "The build process is not available.");
            MAIN.removeCallbacks(RELEASE);
            running++;
        }
        try {
            build = connect().get(CONNECT_MS, TimeUnit.MILLISECONDS);
            Future<String> call = CALLS.submit(() -> build.run(script, argvJson, cwd, ENGINE));
            try {
                return timeoutMs > 0 ? call.get(timeoutMs, TimeUnit.MILLISECONDS) : call.get();
            } catch (TimeoutException late) {
                // Python cannot stop a running tool: the process goes, and the next build starts a fresh one.
                try { Process.killProcess(build.pid()); } catch (Exception gone) { /* already gone */ }
                drop();
                return answer(-9, "", "The build took longer than " + (timeoutMs / 1000) + " s and was stopped.");
            }
        } catch (Exception error) {
            drop();
            Throwable cause = error.getCause() != null ? error.getCause() : error;
            return answer(-1, "", "The build process stopped: " + cause);
        } finally {
            synchronized (BuildProcess.class) {
                if (--running == 0) MAIN.postDelayed(RELEASE, KEEP_MS);
            }
        }
    }

    private static synchronized CompletableFuture<IBuild> connect() {
        if (bound != null && !bound.isCompletedExceptionally()) return bound;
        CompletableFuture<IBuild> future = new CompletableFuture<>();
        ServiceConnection link = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder service) {
                future.complete(IBuild.Stub.asInterface(service));
            }
            @Override public void onServiceDisconnected(ComponentName name) { forget(this); }
            @Override public void onBindingDied(ComponentName name) { forget(this); }
        };
        // BIND_IMPORTANT: the build runs with the engine's own priority, which its foreground service sets.
        if (!context.bindService(new Intent(context, BuildService.class), link,
                Context.BIND_AUTO_CREATE | Context.BIND_IMPORTANT)) {
            future.completeExceptionally(new IllegalStateException("Android did not start the build process"));
            return future;
        }
        connection = link;
        bound = future;
        return future;
    }

    private static synchronized void forget(ServiceConnection link) {
        if (connection != link) return;
        try { context.unbindService(link); } catch (IllegalArgumentException gone) { /* already unbound */ }
        connection = null;
        bound = null;
    }

    private static synchronized void drop() {
        if (connection != null) forget(connection);
    }

    /** A minute without a build: the process goes, and its memory with it (a big reader's build can take 1 GB). */
    private static synchronized void release() {
        if (running != 0 || bound == null) return;
        CompletableFuture<IBuild> link = bound;
        drop();
        CALLS.execute(() -> {
            try { Process.killProcess(link.getNow(null).pid()); } catch (Exception gone) { /* already gone */ }
        });
    }

    private static String answer(int code, String out, String err) {
        try {
            return new JSONObject().put("returncode", code).put("stdout", out).put("stderr", err).toString();
        } catch (Exception impossible) {
            return "{\"returncode\": " + code + ", \"stdout\": \"\", \"stderr\": \"\"}";
        }
    }
}
