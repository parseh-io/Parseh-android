package io.parseh.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.net.Uri;
import android.os.Build;

import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

final class Background {
    private static final String WORK = "parseh-sync";
    private static final String CHANNEL = "parseh-jobs";
    private static volatile boolean foreground;

    static void foreground(boolean visible) {
        foreground = visible;
    }

    static boolean isForeground() {
        return foreground;
    }

    static String choice(Context context) {
        return context.getSharedPreferences("background", Context.MODE_PRIVATE)
                .getString("sync", "hourly-wifi");
    }

    static synchronized String setChoice(Context context, String choice) {
        if (!"hourly-wifi".equals(choice) && !"hourly-any".equals(choice) && !"open-only".equals(choice)) {
            throw new IllegalArgumentException("Unknown background sync setting");
        }
        boolean changed = !choice.equals(choice(context));
        if (changed && !context.getSharedPreferences("background", Context.MODE_PRIVATE)
                .edit().putString("sync", choice).commit()) {
            throw new IllegalStateException("Could not save the background sync setting");
        }
        schedule(context, choice, changed);
        return choice;
    }

    static synchronized void schedule(Context context) {
        schedule(context, choice(context), false);
    }

    private static void schedule(Context context, String choice, boolean changed) {
        WorkManager work = WorkManager.getInstance(context);
        if ("open-only".equals(choice)) {
            work.cancelUniqueWork(WORK);
            return;
        }
        Constraints.Builder constraints = new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED);
        if ("hourly-wifi".equals(choice) && Build.VERSION.SDK_INT >= 28) {
            NetworkRequest wifi = new NetworkRequest.Builder()
                    .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build();
            constraints.setRequiredNetworkRequest(wifi, NetworkType.CONNECTED);
        }
        PeriodicWorkRequest request = new PeriodicWorkRequest.Builder(SyncWorker.class, 1, TimeUnit.HOURS)
                .setConstraints(constraints.build()).setInitialDelay(1, TimeUnit.HOURS).build();
        work.enqueueUniquePeriodicWork(WORK, changed ? ExistingPeriodicWorkPolicy.CANCEL_AND_REENQUEUE
                : ExistingPeriodicWorkPolicy.UPDATE, request);
    }

    static boolean canSync(Context context) {
        String choice = choice(context);
        if ("open-only".equals(choice)) return false;
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        NetworkCapabilities caps = manager.getNetworkCapabilities(manager.getActiveNetwork());
        return caps != null && ("hourly-any".equals(choice) || caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI));
    }

    static boolean notify(Context context, String title, String text, String path) {
        return notify(context, UUID.randomUUID().toString(), title, text, path, tapKey(context));
    }

    static void announce(Context context, Engine.Endpoint endpoint, String tapKey, BooleanSupplier mayNotify)
            throws Exception {
        if (!mayNotify.getAsBoolean()) return;
        JSONArray news = endpoint.request("/__jobs/news", null).getJSONArray("news");
        JSONArray seen = new JSONArray();
        for (int i = 0; i < news.length() && mayNotify.getAsBoolean(); i++) {
            JSONObject job = news.getJSONObject(i);
            String id = job.getString("id");
            if (notify(context, id, job.getString("title"), job.getString("text"), job.getString("link"), tapKey)) {
                seen.put(id);
            }
        }
        if (seen.length() != 0) endpoint.request("/__jobs/news/seen", new JSONObject().put("ids", seen));
    }

    // The launcher activity is exported. Only this installation may supply a queued job destination.
    static synchronized String tapKey(Context context) {
        var prefs = context.getSharedPreferences("background", Context.MODE_PRIVATE);
        String key = prefs.getString("tap-key", null);
        if (key == null) {
            key = UUID.randomUUID().toString();
            if (!prefs.edit().putString("tap-key", key).commit())
                throw new IllegalStateException("Could not save the notification state");
        }
        return key;
    }

    private static boolean notify(Context context, String id, String title, String text, String path, String tapKey) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) return false;
        if (!manager.areNotificationsEnabled()) return false;
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Finished jobs",
                NotificationManager.IMPORTANCE_DEFAULT));
        if (manager.getNotificationChannel(CHANNEL).getImportance() == NotificationManager.IMPORTANCE_NONE) return false;

        if (path == null || !path.startsWith("/") || path.startsWith("//") || path.contains("\\")) {
            path = "/m/settings/jobs/";
        }
        Intent open = new Intent(context, MainActivity.class)
                .setAction(Intent.ACTION_VIEW)
                .setData(new Uri.Builder().scheme("parseh-job").authority("result").appendPath(id).build())
                .putExtra("path", path)
                .putExtra("tap-key", tapKey)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent tap = PendingIntent.getActivity(context, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification notification = new Notification.Builder(context, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(title).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setOnlyAlertOnce(true).setAutoCancel(true).setContentIntent(tap).build();
        try {
            manager.notify(id, 1, notification);
            return true;
        } catch (SecurityException revoked) {
            return false;
        }
    }
}
