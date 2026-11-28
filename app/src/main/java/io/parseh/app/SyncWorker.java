package io.parseh.app;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.util.Log;

import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.TimeUnit;

public final class SyncWorker extends Worker {
    private Engine.Lease lease;

    public SyncWorker(Context context, WorkerParameters parameters) {
        super(context, parameters);
    }

    private synchronized Engine.Lease connect(Context context) {
        if (isStopped() || !Background.canSync(context)) return null;
        lease = Engine.connect(context);
        return lease;
    }

    private synchronized void disconnect() {
        if (lease != null) {
            lease.close();
            lease = null;
        }
    }

    @Override public void onStopped() {
        disconnect();
    }

    @Override public Result doWork() {
        Context context = getApplicationContext();
        if ("open-only".equals(Background.choice(context))) return Result.success();
        if (!Background.canSync(context)) return Result.retry();
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        ConnectivityManager.NetworkCallback network = new ConnectivityManager.NetworkCallback() {
            @Override public void onLost(Network previous) {
                if (!Background.canSync(context)) disconnect();
            }
            @Override public void onCapabilitiesChanged(Network active, NetworkCapabilities caps) {
                if (!Background.canSync(context)) disconnect();
            }
        };
        manager.registerDefaultNetworkCallback(network);
        try {
            Engine.Lease session = connect(context);
            if (session == null) return Result.retry();
            Engine.Endpoint endpoint = session.ready.get(90, TimeUnit.SECONDS);
            if (isStopped() || !Background.canSync(context)) return Result.retry();
            session.sync().get(9, TimeUnit.MINUTES);
            if (isStopped() || !Background.canSync(context)) return Result.retry();
            if (!Background.isForeground()) announce(context, endpoint);
            return Result.success();
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return Result.retry();
        } catch (Exception error) {
            Log.w("Parseh", "Could not finish a background sync", error);
            return Result.retry();
        } finally {
            manager.unregisterNetworkCallback(network);
            disconnect();
        }
    }

    private void announce(Context context, Engine.Endpoint endpoint) throws Exception {
        JSONArray news = endpoint.request("/__jobs/news", null).getJSONArray("news");
        JSONArray seen = new JSONArray();
        for (int i = 0; i < news.length() && !isStopped() && !Background.isForeground(); i++) {
            JSONObject job = news.getJSONObject(i);
            String id = job.getString("id");
            if (Background.notify(context, id, job.getString("title"), job.getString("text"), job.getString("link"))) {
                seen.put(id);
            }
        }
        if (seen.length() != 0) endpoint.request("/__jobs/news/seen", new JSONObject().put("ids", seen));
    }
}
