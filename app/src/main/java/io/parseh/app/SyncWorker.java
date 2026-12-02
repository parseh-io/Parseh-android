package io.parseh.app;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.util.Log;

import androidx.work.WorkInfo;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import java.util.concurrent.CancellationException;
import java.util.concurrent.CompletableFuture;

public final class SyncWorker extends Worker {
    private Engine.Lease lease;
    private final CompletableFuture<Void> released = new CompletableFuture<>();

    public SyncWorker(Context context, WorkerParameters parameters) {
        super(context, parameters);
    }

    private synchronized Engine.Lease connect(Context context) {
        if (isStopped() || !Background.canSync(context)) return null;
        lease = Engine.connect(context);
        return lease;
    }

    private synchronized void disconnect(boolean allowContinuation) {
        if (lease != null) {
            released.complete(null);
            try {
                lease.finishBackgroundSession(allowContinuation);
            } finally {
                lease.close();
                lease = null;
            }
        }
    }

    private boolean schedulerWindowEnded() {
        // Older JobScheduler versions don't report a stop reason. The caller
        // still checks the current setting and network before allowing a handoff.
        if (Build.VERSION.SDK_INT < 31) return true;
        int reason = getStopReason();
        return reason == WorkInfo.STOP_REASON_TIMEOUT || reason == WorkInfo.STOP_REASON_QUOTA;
    }

    @Override public void onStopped() {
        boolean allowContinuation = schedulerWindowEnded() && Background.canSync(getApplicationContext());
        String reason = Build.VERSION.SDK_INT >= 31 ? Integer.toString(getStopReason()) : "unavailable";
        Log.i("Parseh", "Hourly sync worker stopped: reason=" + reason
                + ", allowForegroundContinuation=" + allowContinuation);
        disconnect(allowContinuation);
    }

    @Override public Result doWork() {
        Context context = getApplicationContext();
        if ("open-only".equals(Background.choice(context))) return Result.success();
        if (!Background.canSync(context)) return Result.retry();
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        ConnectivityManager.NetworkCallback network = new ConnectivityManager.NetworkCallback() {
            @Override public void onLost(Network previous) {
                if (!Background.canSync(context)) disconnect(false);
            }
            @Override public void onCapabilitiesChanged(Network active, NetworkCapabilities caps) {
                if (!Background.canSync(context)) disconnect(false);
            }
        };
        manager.registerDefaultNetworkCallback(network);
        boolean finished = false;
        try {
            Engine.Lease session = connect(context);
            if (session == null) return Result.retry();
            Engine.Endpoint endpoint = session.ready.get();
            if (isStopped() || released.isDone() || !Background.canSync(context)) return Result.retry();
            Log.i("Parseh", "Hourly sync worker started");
            // A busy EngineService owns its own foreground lifetime. WorkManager owns
            // this binding until completion, loss of constraints, or its scheduling limit.
            CompletableFuture.anyOf(session.syncInBackground(), released).get();
            if (isStopped() || released.isDone() || !Background.canSync(context)) return Result.retry();
            // The engine's start resumed what Parseh left open; what still waits gets its own start (Resume).
            try {
                org.json.JSONObject pending = Resume.ask(endpoint);
                Resume.record(context, pending);
                Resume.schedule(context, pending);
            } catch (Exception unknown) {
                Log.w("Parseh", "Could not ask Parseh what waits to be resumed", unknown);
            }
            if (!Background.isForeground()) {
                Background.announce(context, endpoint, Background.tapKey(context),
                        () -> !isStopped() && !released.isDone() && !Background.isForeground());
            }
            finished = true;
            return Result.success();
        } catch (CancellationException cancelled) {
            return Result.retry();
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return Result.retry();
        } catch (Exception error) {
            Log.w("Parseh", "Could not finish a background sync", error);
            return Result.retry();
        } finally {
            manager.unregisterNetworkCallback(network);
            disconnect((isStopped() ? schedulerWindowEnded() : finished) && Background.canSync(context));
        }
    }
}
