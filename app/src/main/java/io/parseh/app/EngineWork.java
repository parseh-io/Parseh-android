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
    // Every further record of /__work has a card of its own, tagged by the record, with this id.
    private static final int MORE = 4;
    private static final long MORE_EXPIRES_MS = 90_000;
    // A group of Parseh's own, with no summary: Android then shows each card as it is and never bundles them into a
    // summary of its own, whose tap only returns to Parseh instead of opening the card's page.
    private static final String GROUP = "io.parseh.app.work";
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
    private final Runnable redrawMore = this::drawMore;
    private final java.util.Map<String, String> shownMore = new java.util.HashMap<>();
    private final java.util.Map<String, Long> shownMoreAt = new java.util.HashMap<>();
    private long moreAt;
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
    // Parseh's POST /__network (a0.7.5): whether the network is metered, at start and on every change.
    private ConnectivityManager.NetworkCallback networkWatch;
    private Boolean reportedMetered;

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
        watchNetwork();
        recordPending();
    }

    /** What Parseh still has to resume, kept for the next start of the phone (Resume). */
    private void recordPending() {
        Engine.Endpoint to = endpoint;
        if (closed || to == null) return;
        reader.execute(() -> {
            try { Resume.record(service, Resume.ask(to)); }
            catch (Exception error) { Log.w("Parseh", "Could not ask Parseh what waits to be resumed", error); }
        });
    }

    /** Parseh holds large downloads back on a metered network unless the person allows them; it asks the shell. */
    private void watchNetwork() {
        ConnectivityManager manager = service.getSystemService(ConnectivityManager.class);
        NetworkCapabilities now = manager.getNetworkCapabilities(manager.getActiveNetwork());
        if (now != null) reportNetwork(metered(now));
        networkWatch = new ConnectivityManager.NetworkCallback() {
            @Override public void onCapabilitiesChanged(android.net.Network network, NetworkCapabilities caps) {
                boolean value = metered(caps);
                main.post(() -> reportNetwork(value));
            }
        };
        try {
            manager.registerDefaultNetworkCallback(networkWatch, main);
        } catch (RuntimeException refused) {
            networkWatch = null;
            Log.w("Parseh", "Could not follow the network", refused);
        }
    }

    private static boolean metered(NetworkCapabilities caps) {
        return !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
                && !(Build.VERSION.SDK_INT >= 30 && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_TEMPORARILY_NOT_METERED));
    }

    private void reportNetwork(boolean value) {
        if (closed || endpoint == null || Boolean.valueOf(value).equals(reportedMetered)) return;
        reportedMetered = value;
        Engine.Endpoint to = endpoint;
        reader.execute(() -> {
            try {
                byte[] body = ("{\"metered\": " + value + "}").getBytes(StandardCharsets.UTF_8);
                int status = to.post("/__network", "application/json", body, 10_000).getInt("status");
                // A Parseh before a0.7.5 has no such door (404): nothing to tell it.
                if (status / 100 != 2 && status != 404) Log.w("Parseh", "Parseh answered /__network with " + status);
            } catch (Exception error) {
                main.post(() -> { if (Boolean.valueOf(value).equals(reportedMetered)) reportedMetered = null; });
                Log.w("Parseh", "Could not tell Parseh about the network", error);
            }
        });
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
        String text = "Your computers", more = null, key = "";
        long done, total;
        // No count is known: an indeterminate bar, with the stage in the text.
        boolean indeterminate;
        // Work on this device, not with a computer: its card returns to Parseh as it was.
        boolean here;
        java.util.List<Work> others = java.util.Collections.emptyList();
        Work(String title, boolean transferring) {
            this.title = title;
            this.transferring = transferring;
        }
        String card() {
            return title + "\n" + text + "\n" + more + "\n" + done + "/" + total + "\n" + indeterminate + here;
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

    /** Which record leads the card: sync and file transfers, then jobs sent and followed, then work here. */
    private static int order(JSONObject record) {
        String what = record.optString("what"), phase = record.optString("phase");
        if (!what.equals("job")) return 0;
        if (phase.equals("sending")) return 1;
        return phase.equals("here") ? 3 : 2;
    }

    private static String recordKey(JSONObject r) {
        String id = r.optString("id");
        if (!id.isEmpty()) return r.optString("what") + ":" + r.optString("phase") + ":" + id;
        return r.optString("what") + ":" + r.optString("phase") + ":" + r.optString("partner") + ":"
                + direction(r) + ":" + r.optString("file") + ":" + r.optString("kind") + ":" + r.optString("title");
    }

    /** The notification for one snapshot of /__work: its first record on the card, each other on a card of its own. */
    private Work fromSnapshot(JSONObject state) {
        JSONArray work = state == null ? null : state.optJSONArray("work");
        if (work == null || work.length() == 0 || !state.optBoolean("busy")) return null;
        java.util.List<JSONObject> records = new java.util.ArrayList<>();
        for (int i = 0; i < work.length(); i++) {
            JSONObject record = work.optJSONObject(i);
            if (record != null) records.add(record);
        }
        if (records.isEmpty()) return null;
        // A stable sort: records of one rank keep Parseh's order.
        records.sort((a, b) -> Integer.compare(order(a), order(b)));
        Work result = describe(records.get(0));
        // The visible page words its own record, for example the first sync of a fresh device.
        if (visible && pageRecord != null && sameOperation(pageRecord, records.get(0))) {
            String said = pageRecord.optString("line").trim();
            if (!said.isEmpty()) result.text = said;
        }
        if (records.size() > 1) {
            result.more = (records.size() - 1) + " more under way";
            result.others = new java.util.ArrayList<>();
            java.util.Set<String> keys = new java.util.HashSet<>();
            for (JSONObject record : records.subList(1, records.size())) {
                Work other = describe(record);
                if (keys.add(other.key)) result.others.add(other);
            }
        }
        return result;
    }

    /** One record of /__work in words, with its bar: counted when a total is known, indeterminate otherwise. */
    static Work describe(JSONObject shown) {
        String partner = partnerName(shown);
        String what = shown.optString("what");
        String phase = shown.optString("phase");
        String title = shown.optString("title").trim();
        String stage = shown.optString("stage").trim();
        boolean receiving = direction(shown).equals("receiving");
        Work result;
        StringBuilder line = new StringBuilder();
        if (what.equals("fetch")) {
            result = new Work("Parseh is fetching a file from " + partner, true);
            line.append("saving".equals(phase) ? "Saving" : "Receiving");
            if (!title.isEmpty()) line.append(' ').append(title);
        } else if (what.equals("job") && phase.equals("here")) {
            // Work on this device: Parseh's title is a whole sentence ("Rebuilding the reader of …").
            result = new Work(title.isEmpty() ? "Parseh is working on this device" : title, true);
            result.here = true;
            line.append(stage);
        } else if (what.equals("job")) {
            boolean sending = "sending".equals(phase);
            result = sending ? new Work("Sending work to " + partner, true)
                    : new Work("Following work on " + partner, false);
            line.append(sending ? "Sending" : "Working on");
            if (!title.isEmpty()) line.append(' ').append(title);
            if (!sending && !stage.isEmpty()) line.append(" · ").append(stage);
        } else {
            result = new Work("Parseh is syncing with " + partner, true);
            line.append(receiving ? "Receiving" : "Sending");
            if (!title.isEmpty()) line.append(' ').append(title);
        }
        long done = shown.optLong("done"), total = shown.optLong("total");
        long bytesDone = shown.optLong("bytes_done"), bytesTotal = shown.optLong("bytes_total");
        if (total > 0) sep(line).append(done).append(" of ").append(total);
        if (bytesTotal > 0) sep(line).append(size(bytesDone)).append(" of ").append(size(bytesTotal));
        if (line.length() == 0) line.append("Under way");
        result.text = line.toString();
        if (bytesTotal > 0) {
            result.done = Math.min(bytesDone, bytesTotal);
            result.total = bytesTotal;
        } else if (total > 0) {
            result.done = Math.min(done, total);
            result.total = total;
        } else {
            result.indeterminate = true;
        }
        result.key = recordKey(shown);
        return result;
    }

    private static StringBuilder sep(StringBuilder line) {
        return line.length() == 0 ? line : line.append(" · ");
    }

    private void observed(Work result, boolean valid) {
        if (closed || cancelledWorker) return;
        if (valid) {
            if (result != null) {
                lastConfirmed = SystemClock.elapsedRealtime();
                // Work that begins is noted at once: if the device dies during it, the note is what resumes it.
                if (active == null) recordPending();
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
        drawMore();
        // A foreground service raises process priority but does not itself keep a sleeping CPU running.
        // Renew only for local transfer work. A missed poll cannot leak a wake lock.
        if (shown.transferring || anyTransferring()) transferLock.acquire(60_000);
        else releaseCpu();
    }

    private void redraw() {
        if (active != null && foreground) refresh();
    }

    private boolean anyTransferring() {
        if (active == null) return false;
        for (Work other : active.others) if (other.transferring) return true;
        return false;
    }

    /** Each further record of /__work on a card of its own, while the first one's card is shown. */
    private void drawMore() {
        main.removeCallbacks(redrawMore);
        java.util.List<Work> others = active != null && (foreground || fallbackTitle != null)
                ? active.others : java.util.Collections.emptyList();
        NotificationManager manager = service.getSystemService(NotificationManager.class);
        java.util.Set<String> keep = new java.util.HashSet<>();
        for (Work other : others) keep.add(other.key);
        for (String gone : new java.util.ArrayList<>(shownMore.keySet())) {
            if (keep.contains(gone)) continue;
            manager.cancel(gone, MORE);
            shownMore.remove(gone);
            shownMoreAt.remove(gone);
        }
        if (others.isEmpty()) return;
        long now = SystemClock.elapsedRealtime();
        if (now - moreAt < REDRAW_MS) {
            // Android drops rapid updates. Show the newest progress once a second.
            main.postDelayed(redrawMore, REDRAW_MS - (now - moreAt));
            return;
        }
        boolean drew = false;
        for (Work other : others) {
            Long at = shownMoreAt.get(other.key);
            // Unchanged cards are posted again before they expire: a card outlives no process that died.
            if (other.card().equals(shownMore.get(other.key)) && at != null && now - at < MORE_EXPIRES_MS / 2) continue;
            try {
                manager.notify(other.key, MORE, notification(other, MORE_EXPIRES_MS));
                shownMore.put(other.key, other.card());
                shownMoreAt.put(other.key, now);
                drew = true;
            } catch (SecurityException revoked) {
                return;
            }
        }
        if (drew) moreAt = now;
        main.postDelayed(redrawMore, MORE_EXPIRES_MS / 2);
    }

    private void clearMore() {
        main.removeCallbacks(redrawMore);
        NotificationManager manager = service.getSystemService(NotificationManager.class);
        for (String key : shownMore.keySet()) manager.cancel(key, MORE);
        shownMore.clear();
        shownMoreAt.clear();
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
            drawMore();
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
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Work in progress", NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("Sync, files from your computers, jobs they run for this device, and long work here.");
        channel.setShowBadge(false);
        manager.createNotificationChannel(channel);
        Intent open = work.here
                ? new Intent(service, MainActivity.class).setAction(Intent.ACTION_MAIN)
                        .addCategory(Intent.CATEGORY_LAUNCHER).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                : new Intent(service, MainActivity.class).setAction(EngineService.SHOW_COMPUTERS)
                        .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap = PendingIntent.getActivity(service, work.here ? NOTIFICATION + 3 : NOTIFICATION, open,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder card = new Notification.Builder(service, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle(work.title)
                .setContentText(work.text).setContentIntent(tap)
                .setOnlyAlertOnce(true).setShowWhen(false).setOngoing(true).setTimeoutAfter(expiresAfter)
                .setGroup(GROUP);
        if (work.more != null) card.setSubText(work.more);
        if (work.total > 0) card.setProgress(1000, (int) (work.done * 1000 / work.total), false);
        else if (work.indeterminate) card.setProgress(0, 0, true);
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
                .setOnlyAlertOnce(true).setShowWhen(false).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE)
                .setGroup(GROUP);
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
        if (finished) recordPending();
        active = null;
        clearMore();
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
        if (networkWatch != null) {
            try { service.getSystemService(ConnectivityManager.class).unregisterNetworkCallback(networkWatch); }
            catch (RuntimeException gone) { /* already unregistered */ }
            networkWatch = null;
        }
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
