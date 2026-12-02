// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.Context;
import android.os.SystemClock;
import android.util.Log;

import androidx.work.Worker;
import androidx.work.WorkerParameters;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

/** Starts Parseh so it goes on with the work it left open, and holds it while that work runs (Resume). */
public final class ResumeWorker extends Worker {
    // Inside WorkManager's ten-minute window: what is left goes on at the next start.
    private static final long WINDOW_MS = 9 * 60_000;
    private Engine.Lease lease;

    public ResumeWorker(Context context, WorkerParameters parameters) { super(context, parameters); }

    @Override public void onStopped() { close(); }

    private synchronized void close() {
        if (lease != null) { lease.close(); lease = null; }
    }

    @Override public Result doWork() {
        Context context = getApplicationContext();
        long end = SystemClock.elapsedRealtime() + WINDOW_MS;
        try {
            Engine.Lease session;
            synchronized (this) {
                if (isStopped()) return Result.retry();
                session = lease = Engine.connect(context);
            }
            Engine.Endpoint endpoint = session.ready.get();
            Log.i("Parseh", "Resume worker started");
            String cursor = null;
            boolean answered = false;
            while (!isStopped() && SystemClock.elapsedRealtime() < end) {
                // Parseh answers /__ready before its recovery has begun: the first long-poll answer, not the first
                // snapshot, says whether anything runs.
                String query = cursor == null ? "" : "?after=" + URLEncoder.encode(cursor, StandardCharsets.UTF_8.name());
                JSONObject work = endpoint.request("/__work" + query, null, 30_000);
                cursor = work.optString("cursor", null);
                if (work.optBoolean("busy")) { answered = true; continue; }
                if (!answered && query.isEmpty()) continue;
                JSONObject pending = Resume.ask(endpoint);
                Resume.record(context, pending);
                if (pending.optInt("pending") > 0) Resume.schedule(context, pending);
                Log.i("Parseh", "Resume worker finished: " + pending);
                return Result.success();
            }
            return Result.retry();
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return Result.retry();
        } catch (Exception error) {
            Log.w("Parseh", "Could not resume Parseh's open work", error);
            return Result.retry();
        } finally {
            close();
        }
    }
}
