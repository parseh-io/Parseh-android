// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** Runs in :engine. All lifecycle decisions (including stopping the service) run on main. */
final class EngineWork {
    private static final long POLL_MS = 3_000;
    private static final long REDRAW_MS = 1_000;
    private static final int NOTIFICATION = 2;
    private static final String CHANNEL = "parseh-sync-active";
    private static final String READY_CHANNEL = "parseh-ready";
    private final EngineService service;
    private final Handler main;
    private final ExecutorService reader = Executors.newSingleThreadExecutor();
    private final PowerManager.WakeLock transferLock;
    private final Runnable poll = this::inspect;
    private final Runnable releaseStarted = this::stopStarted;
    private final Runnable retryVisible = this::retryVisiblePromotion;
    private final Runnable redraw = this::redraw;
    private Engine.Endpoint endpoint;
    private boolean requesting, foreground, started, denied, closed;
    private volatile boolean visible, workerAttached;
    private boolean syncing, cancelledWorker, recheckAfterHide, retriedVisible;
    private long workerId;
    private long lastConfirmed;
    private String workerNetwork, shownTitle, shownCard;
    private long shownAt;
    // The engine's own work door, read by a long poll.
    private Thread watcher;
    private JSONObject snapshot, pageRecord;
    private boolean snapshotValid;
    private String fallbackTitle;
    private long refreshFallbackAt;
    private Work active;
    // Kept: the activity is in recent apps, so the engine and the page stay alive in a quiet foreground service.
    private boolean kept, keepBound;
    private final ServiceConnection keepPage = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder binder) {}
        @Override public void onServiceDisconnected(ComponentName name) {}
    };
    private static final Work READY = new Work("Parseh is ready", false);
    static {
        READY.text = "Tap to return. Swipe Parseh away from recent apps to close it.";
    }
    String notificationKey;

    EngineWork(EngineService service, Handler main) {
        this.service = service;
        this.main = main;
        transferLock = service.getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Parseh:transfer");
        transferLock.setReferenceCounted(false);
    }

    /** Parseh's /__work snapshot is authoritative. Its cursor makes each read wait for a change. */
    void ready(Engine.Endpoint endpoint) {
        if (closed) return;
        this.endpoint = endpoint;
        watcher = new Thread(() -> {
            String cursor = null;
            while (!closed) {
                try {
                    String query = cursor == null ? "" : "?after=" + URLEncoder.encode(cursor, StandardCharsets.UTF_8.name());
                    // Parseh holds an unchanged cursor for at most 20 seconds.
                    JSONObject arrived = endpoint.request("/__work" + query, null, 30_000);
                    String next = arrived.optString("cursor", null);
                    if (next == null || !next.equals(cursor)) main.post(() -> snapshotArrived(arrived, true));
                    cursor = next;
                    // Byte progress changes constantly. A short pause bounds the requests during a transfer.
                    if (arrived.optBoolean("busy")) Thread.sleep(250);
                } catch (InterruptedException stopped) {
                    return;
                } catch (Exception error) {
                    if (closed) return;
                    Log.w("Parseh", "Could not read /__work", error);
                    cursor = null;
                    main.post(() -> snapshotArrived(null, false));
                    try { Thread.sleep(2_500); } catch (InterruptedException stopped) { return; }
                }
            }
        }, "Parseh work");
        watcher.setDaemon(true);
        watcher.start();
    }

    private void snapshotArrived(JSONObject value, boolean valid) {
        if (valid) snapshot = value;
        snapshotValid = valid;
        inspect();
    }

    /** The page's optional signals. Its line is used while it is on screen. Protection follows /__work. */
    void pageWork(String record) {
        try {
            pageRecord = record == null ? null : new JSONObject(record);
        } catch (Exception malformed) {
            pageRecord = null;
        }
        inspect();
    }

    void setVisible(boolean value) {
        boolean becameVisible = value && !visible;
        visible = value;
        if (!value) pageRecord = null;
        recheckAfterHide = !value;
        if (visible) {
            // An opened app can run its own sync, independently of the hourly network preference.
            if (becameVisible) resetPromotion();
            cancelledWorker = false;
            workerNetwork = null;
        }
        inspect();
    }

    void beginSync() {
        syncing = true;
        inspect();
    }

    void attachWorker(long owner, String choice) {
        workerId = owner;
        workerAttached = true;
        workerNetwork = visible ? null : choice;
        cancelledWorker = false;
        inspect();
    }

    void endSync() {
        syncing = false;
        inspect();
    }

    void finishWorker(long owner, boolean allowContinuation) {
        if (owner != workerId) return;
        workerAttached = false;
        if (!visible) clearBoundNotification();
        if (!visible && workerNetwork != null && !allowContinuation) {
            cancelledWorker = true;
            endProtection(false);
            stopStarted();
        } else {
            inspect();
        }
    }

    boolean networkAvailable(String choice) {
        ConnectivityManager manager = service.getSystemService(ConnectivityManager.class);
        NetworkCapabilities caps = manager.getNetworkCapabilities(manager.getActiveNetwork());
        return caps != null && ("hourly-any".equals(choice) ||
                ("hourly-wifi".equals(choice) && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)));
    }

    private void inspect() {
        main.removeCallbacks(poll);
        if (closed || endpoint == null || cancelledWorker) return;
        if (!visible && workerNetwork != null && !networkAvailable(workerNetwork)) {
            finishWorker(workerId, false);
            return;
        }
        // Until the first snapshot arrives, the binding's own sync stays alive.
        observed(snapshotValid ? fromSnapshot(snapshot) : null, snapshotValid);
    }

    private static final class Work {
        final String title;
        final boolean transferring;
        String text = "Your computers", more = null;
        long done, total;
        Work(String title, boolean transferring) {
            this.title = title;
            this.transferring = transferring;
        }
        String card() {
            return title + "\n" + text + "\n" + more + "\n" + done + "/" + total;
        }
    }

    private static String partnerName(JSONObject record) {
        String name = record.isNull("partner_name") ? "" : record.optString("partner_name").trim();
        return name.isEmpty() ? "another device" : name;
    }

    private static String size(long bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return Math.round(bytes / 1024.0) + " KiB";
        return String.format(java.util.Locale.ROOT, "%.1f MiB", bytes / 1048576.0);
    }

    private static String direction(JSONObject record) {
        String way = record.optString("direction");
        if (way.equals("sending") || way.equals("receiving")) return way;
        return "sending".equals(record.optString("phase")) ? "sending" : "receiving";
    }

    private static boolean sameOperation(JSONObject a, JSONObject b) {
        return a.optString("what").equals(b.optString("what")) && a.optString("partner").equals(b.optString("partner"))
                && direction(a).equals(direction(b)) && a.optString("file").equals(b.optString("file"));
    }

    /** The notification for one snapshot of /__work. Sync and file transfers come before a computer's job. */
    private Work fromSnapshot(JSONObject state) {
        JSONArray work = state == null ? null : state.optJSONArray("work");
        if (work == null || work.length() == 0 || !state.optBoolean("busy")) return null;
        JSONObject shown = null;
        for (int i = 0; i < work.length() && shown == null; i++) {
            JSONObject record = work.optJSONObject(i);
            if (record != null && !"job".equals(record.optString("phase"))) shown = record;
        }
        if (shown == null) shown = work.optJSONObject(0);
        if (shown == null) return null;
        String partner = partnerName(shown);
        String what = shown.optString("what");
        String phase = shown.optString("phase");
        boolean receiving = direction(shown).equals("receiving");
        Work result;
        if (what.equals("fetch")) {
            result = new Work("Parseh is fetching a file from " + partner, true);
        } else if (what.equals("job")) {
            result = "sending".equals(phase) ? new Work("Sending work to " + partner, true)
                    : new Work("Following work on " + partner, false);
        } else {
            result = new Work("Parseh is syncing with " + partner, true);
        }
        StringBuilder line = new StringBuilder();
        if (what.equals("sync")) line.append(receiving ? "Receiving" : "Sending");
        else if (what.equals("fetch")) line.append("saving".equals(phase) ? "Saving" : "Receiving");
        else line.append("sending".equals(phase) ? "Sending" : "Working on");
        String title = shown.optString("title").trim();
        if (!title.isEmpty()) line.append(' ').append(title);
        long done = shown.optLong("done"), total = shown.optLong("total");
        long bytesDone = shown.optLong("bytes_done"), bytesTotal = shown.optLong("bytes_total");
        if (total > 0) line.append(" · ").append(done).append(" of ").append(total);
        if (bytesTotal > 0) line.append(" · ").append(size(bytesDone)).append(" of ").append(size(bytesTotal));
        result.text = line.toString();
        // The visible page words its own record, for example the first sync of a fresh device.
        if (visible && pageRecord != null && sameOperation(pageRecord, shown)) {
            String said = pageRecord.optString("line").trim();
            if (!said.isEmpty()) result.text = said;
        }
        if (bytesTotal > 0) {
            result.done = Math.min(bytesDone, bytesTotal);
            result.total = bytesTotal;
        } else if (total > 0) {
            result.done = Math.min(done, total);
            result.total = total;
        }
        if (work.length() > 1) result.more = (work.length() - 1) + " more under way";
        return result;
    }

    private void observed(Work result, boolean valid) {
        if (closed || cancelledWorker) return;
        if (valid) {
            if (result != null) {
                lastConfirmed = SystemClock.elapsedRealtime();
                active = result;
                main.removeCallbacks(releaseStarted);
                if (foreground) refresh();
                else if (!requesting && !denied) requestStart();
                else if (denied) showBoundNotification();
            } else if (!syncing || active == null) {
                boolean wasActive = active != null;
                endProtection(wasActive);
            }
        } else if (active != null && !syncing && SystemClock.elapsedRealtime() - lastConfirmed >= 30_000) {
            // An unavailable local status endpoint must not leave a stale job in the
            // foreground indefinitely. Transfer hooks and journal changes can confirm it again.
            endProtection(true);
        }
        if (syncing || active != null || recheckAfterHide ||
                (!valid && (visible || workerAttached))) {
            recheckAfterHide = false;
            main.postDelayed(poll, POLL_MS);
        }
    }

    private void requestStart() {
        try {
            // A binding alone cannot retain a service after the last Activity/Worker unbinds.
            requesting = true;
            service.startForegroundService(new Intent(service, EngineService.class));
        } catch (IllegalStateException | SecurityException restricted) {
            promotionDenied(restricted);
        }
    }

    void onStarted(int startId) {
        started = true;
        requesting = false;
        if (kept && !closed) {
            refresh(true);
            return;
        }
        if (active == null || cancelledWorker || closed) {
            // A transfer can finish between startForegroundService and this callback.
            // Its request still obliges us to call startForeground promptly.
            active = new Work("Finishing sync", false);
            refresh();
            endProtection(false);
            service.stopSelf(startId);
            started = false;
            return;
        }
        refresh();
    }

    private int foregroundType() {
        // specialUse has no daily budget, so a kept session is never cut by Android 15's dataSync timeout.
        // Work that runs without the app in recents keeps its dataSync promotion.
        return kept && Build.VERSION.SDK_INT >= 34 ? ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
                : ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC;
    }

    private void refresh() { refresh(false); }

    private void refresh(boolean force) {
        main.removeCallbacks(redraw);
        Work shown = active != null ? active : kept ? READY : null;
        if (shown == null) return;
        long now = SystemClock.elapsedRealtime();
        String key = shown.card() + "\n" + foregroundType();
        boolean changed = force || !key.equals(shownCard);
        if (changed && !force && foreground && shown.title.equals(shownTitle) && now - shownAt < REDRAW_MS) {
            // Android drops rapid updates to one notification. Show the newest progress once a second.
            main.postDelayed(redraw, REDRAW_MS - (now - shownAt));
        } else if (changed) {
            try {
                Notification card = notification(shown, 0);
                if (Build.VERSION.SDK_INT >= 29) {
                    service.startForeground(NOTIFICATION, card, foregroundType());
                } else {
                    service.startForeground(NOTIFICATION, card);
                }
                foreground = true;
                fallbackTitle = null; // Android replaced the same notification ID.
                shownTitle = shown.title;
                shownCard = key;
                shownAt = now;
            } catch (IllegalStateException | SecurityException restricted) {
                promotionDenied(restricted);
                stopStarted();
                return;
            }
        }
        // A foreground service raises process priority but does not itself keep a sleeping CPU running.
        // Renew only for local transfer work. A missed poll cannot leak a wake lock.
        if (shown.transferring) transferLock.acquire(60_000);
        else releaseCpu();
    }

    private void redraw() {
        if (active != null && foreground) refresh();
    }

    private void promotionDenied(RuntimeException error) {
        Log.w("Parseh", "Android deferred foreground sync; the current binding can still finish it", error);
        requesting = false;
        denied = true;
        releaseCpu();
        showBoundNotification();
        // On a return immediately after a quota timeout, Android can accept the
        // start request before it resets the previous budget for startForeground.
        if (visible && !retriedVisible) {
            retriedVisible = true;
            main.postDelayed(retryVisible, POLL_MS);
        }
    }

    private void retryVisiblePromotion() {
        if (visible && active != null && !closed && !cancelledWorker) {
            denied = false;
            inspect();
        }
    }

    private void resetPromotion() {
        main.removeCallbacks(retryVisible);
        denied = false;
        retriedVisible = false;
    }

    private void showBoundNotification() {
        if (active == null || foreground) return;
        long now = SystemClock.elapsedRealtime();
        if (active.card().equals(fallbackTitle) && now < refreshFallbackAt) return;
        NotificationManager manager = service.getSystemService(NotificationManager.class);
        if (!manager.areNotificationsEnabled() || (Build.VERSION.SDK_INT >= 33 &&
                service.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != android.content.pm.PackageManager.PERMISSION_GRANTED)) return;
        // A binding still owns this transfer. The expiry covers abrupt process death.
        try {
            manager.notify(NOTIFICATION, notification(active, 30_000));
            fallbackTitle = active.card();
            refreshFallbackAt = now + 15_000;
        } catch (SecurityException revoked) {
            clearBoundNotification();
        }
    }

    private void clearBoundNotification() {
        if (fallbackTitle == null) return;
        service.getSystemService(NotificationManager.class).cancel(NOTIFICATION);
        fallbackTitle = null;
    }

    private Notification notification(Work work, long expiresAfter) {
        if (work == READY) return readyNotification();
        NotificationManager manager = service.getSystemService(NotificationManager.class);
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Sync in progress", NotificationManager.IMPORTANCE_LOW);
        channel.setShowBadge(false);
        manager.createNotificationChannel(channel);
        Intent open = new Intent(service, MainActivity.class).setAction(EngineService.SHOW_COMPUTERS)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap = PendingIntent.getActivity(service, NOTIFICATION, open,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder card = new Notification.Builder(service, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle(work.title)
                .setContentText(work.text).setContentIntent(tap)
                .setOnlyAlertOnce(true).setShowWhen(false).setOngoing(true).setTimeoutAfter(expiresAfter);
        if (work.more != null) card.setSubText(work.more);
        if (work.total > 0) card.setProgress(1000, (int) (work.done * 1000 / work.total), false);
        if (Build.VERSION.SDK_INT >= 31) card.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return card.build();
    }

    /** The quiet card Android requires while Parseh is kept. Its channel can be silenced on its own. */
    private Notification readyNotification() {
        NotificationManager manager = service.getSystemService(NotificationManager.class);
        NotificationChannel channel = new NotificationChannel(READY_CHANNEL, "Parseh is open",
                NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("Shown while Parseh stays ready in recent apps. Silence it here if you like.");
        channel.setShowBadge(false);
        channel.setSound(null, null);
        channel.enableVibration(false);
        manager.createNotificationChannel(channel);
        // The launcher's own intent returns to the task as it was, on the same page.
        Intent open = new Intent(service, MainActivity.class).setAction(Intent.ACTION_MAIN)
                .addCategory(Intent.CATEGORY_LAUNCHER).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        PendingIntent tap = PendingIntent.getActivity(service, NOTIFICATION + 1, open,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent close = PendingIntent.getService(service, NOTIFICATION + 2,
                new Intent(service, EngineService.class).setAction(EngineService.CLOSE),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder card = new Notification.Builder(service, READY_CHANNEL)
                .setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle(READY.title)
                .setContentText(READY.text).setContentIntent(tap)
                .addAction(new Notification.Action.Builder(null, "Close Parseh", close).build())
                .setOnlyAlertOnce(true).setShowWhen(false).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE);
        if (Build.VERSION.SDK_INT >= 31) card.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_DEFERRED);
        return card.build();
    }

    /** The activity is on screen: hold the engine and the page until the task leaves recent apps. */
    void keep() {
        if (closed) return;
        kept = true;
        started = true;
        requesting = false;
        denied = false;
        main.removeCallbacks(releaseStarted);
        if (!keepBound) keepBound = service.bindService(new Intent(service, KeepService.class), keepPage,
                Context.BIND_AUTO_CREATE);
        // Each start request asks for startForeground again, even when the card has not changed.
        refresh(true);
        if (!foreground) {
            // Android refused the promotion. The activity's binding still holds the engine while it is open.
            kept = false;
            releaseKeptPage();
            stopStarted();
        }
    }

    /** Removed from recents, or closed from the card. Work under way finishes under its own promotion. */
    void endKeep() {
        if (!kept) {
            if (active == null) stopStarted();
            return;
        }
        kept = false;
        releaseKeptPage();
        if (active != null) {
            refresh();
            return;
        }
        if (foreground) {
            service.stopForeground(Service.STOP_FOREGROUND_REMOVE);
            foreground = false;
        }
        shownTitle = null;
        shownCard = null;
        stopStarted();
    }

    boolean isKept() { return kept; }

    private void releaseKeptPage() {
        if (!keepBound) return;
        keepBound = false;
        try { service.unbindService(keepPage); } catch (IllegalArgumentException gone) { /* already unbound */ }
    }

    private void releaseCpu() {
        if (transferLock.isHeld()) transferLock.release();
    }

    private void endProtection(boolean finished) {
        active = null;
        clearBoundNotification();
        if (finished && visible) resetPromotion();
        if (kept && !closed) {
            refresh();
        } else if (foreground) {
            service.stopForeground(Service.STOP_FOREGROUND_REMOVE);
            foreground = false;
        }
        releaseCpu();
        main.removeCallbacks(redraw);
        if (!kept) {
            shownTitle = null;
            shownCard = null;
        }
        if (finished && !visible && !workerAttached && notificationKey != null) {
            reader.execute(() -> {
                try { Background.announce(service, endpoint, notificationKey, () -> !visible && !workerAttached); }
                catch (Exception error) { Log.w("Parseh", "Could not announce finished jobs", error); }
            });
        }
        if (finished && started) {
            main.removeCallbacks(releaseStarted);
            main.postDelayed(releaseStarted, EngineService.IDLE_GRACE_MS);
        }
    }

    private void stopStarted() {
        main.removeCallbacks(releaseStarted);
        if (kept) return;
        if (started) service.stopSelf();
        started = false;
    }

    void timedOut() {
        denied = true;
        endProtection(false);
        stopStarted();
        // Android 15's dataSync budget is shared across the app. No restart until a visible launch.
        service.stopSelf();
    }

    void close() {
        closed = true;
        kept = false;
        releaseKeptPage();
        main.removeCallbacks(poll);
        main.removeCallbacks(releaseStarted);
        main.removeCallbacks(retryVisible);
        main.removeCallbacks(redraw);
        endProtection(false);
        if (watcher != null) watcher.interrupt();
        reader.shutdownNow();
    }
}
