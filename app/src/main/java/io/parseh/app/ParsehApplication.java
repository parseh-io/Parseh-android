// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.ActivityManager;
import android.app.Application;
import android.app.ApplicationExitInfo;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Build;
import android.util.Log;

import androidx.annotation.OptIn;
import androidx.annotation.RequiresApi;
import androidx.work.Configuration;
import androidx.work.ExperimentalConfigurationApi;

import java.io.File;
import java.util.List;

/**
 * WorkManager's start, so that removing Parseh from recent apps does not break its next background run.
 *
 * Android records that removal as an exit "requested by the user" whose description ends in "remove task", and WorkManager takes
 * any such exit for a force stop. At its next start it then reschedules every job: the job that started the process
 * is stopped, and the sync runs on with no job holding the process. Android counts the process as cached and kills
 * it for the call it holds open to the engine ("excessive binder traffic during cached"), and the sync is lost.
 *
 * So, before WorkManager opens, the exits since its last force-stop check are read: when every exit "requested by the
 * user" is a removal from recent apps, the check's time is moved past them. A real force stop (which does cancel the
 * jobs) is left for WorkManager to see. WorkManager's own scheduler inside the process is off as well: work runs only
 * as Android's jobs, which keep the process alive while they run.
 */
public final class ParsehApplication extends Application implements Configuration.Provider {
    // WorkManager 2.12's store: WorkDatabasePathHelper and PreferenceUtils.
    private static final String WORK_DATABASE = "androidx.work.workdb";
    private static final String LAST_FORCE_STOP = "last_force_stop_ms";
    // The description reads "[REMOVE TASK] remove task" on Android 16; a force stop's is "[FORCE STOP] stop <package> …".
    private static final String REMOVED_FROM_RECENTS = "remove task";
    static final String SITE_PROCESS = ":site";

    @Override public void onCreate() {
        super.onCreate();
        // The site view's process keeps its WebView data apart from the pages' (SiteActivity); before any WebView there.
        if (Build.VERSION.SDK_INT >= 28 && Application.getProcessName().endsWith(SITE_PROCESS)) {
            android.webkit.WebView.setDataDirectorySuffix("site");
        }
        if (Build.VERSION.SDK_INT >= 28 && getPackageName().equals(Application.getProcessName())) {
            // A new generation at every start of the main process, before any activity: a view can only open after
            // this, and it keeps its store only within one generation (SitePolicy.keepStore), wiping it otherwise in
            // its own process before it loads anything.
            try {
                java.nio.file.Files.write(new File(getFilesDir(), SitePolicy.GENERATION_FILE).toPath(),
                        java.util.UUID.randomUUID().toString().getBytes(java.nio.charset.StandardCharsets.US_ASCII));
            } catch (java.io.IOException e) {
                new File(getFilesDir(), SitePolicy.GENERATION_FILE).delete();   // no generation: the next view wipes its store
            }
        }
        if (Build.VERSION.SDK_INT >= 30 && getPackageName().equals(Application.getProcessName())) {
            forgetRemovalsFromRecents();
        }
    }

    // Marked experimental in WorkManager 2.12: it is the one setting WorkManager offers for this.
    @OptIn(markerClass = ExperimentalConfigurationApi.class)
    @Override public Configuration getWorkManagerConfiguration() {
        return new Configuration.Builder().setGreedySchedulerEnabled(false).build();
    }

    // Android 11 is the first to record why a process ended, and WorkManager reads it only from there.
    @RequiresApi(30)
    private void forgetRemovalsFromRecents() {
        File store = new File(getNoBackupFilesDir(), WORK_DATABASE);
        if (!store.exists()) return;
        try {
            List<ApplicationExitInfo> exits = getSystemService(ActivityManager.class)
                    .getHistoricalProcessExitReasons(null, 0, 0);
            try (SQLiteDatabase db = SQLiteDatabase.openDatabase(store.getPath(), null,
                    SQLiteDatabase.OPEN_READWRITE | SQLiteDatabase.ENABLE_WRITE_AHEAD_LOGGING)) {
                long checked = 0;
                try (Cursor row = db.rawQuery("SELECT long_value FROM Preference WHERE `key`=?",
                        new String[] {LAST_FORCE_STOP})) {
                    if (row.moveToFirst() && !row.isNull(0)) checked = row.getLong(0);
                }
                long latest = -1;
                for (ApplicationExitInfo exit : exits) {
                    if (exit.getReason() != ApplicationExitInfo.REASON_USER_REQUESTED || exit.getTimestamp() < checked) {
                        continue;
                    }
                    String said = exit.getDescription();
                    if (said == null || !said.endsWith(REMOVED_FROM_RECENTS)) {
                        // A real force stop: WorkManager must reschedule, so nothing is changed.
                        Log.i("Parseh", "Stopped by the user (" + said + "): WorkManager reschedules");
                        return;
                    }
                    latest = Math.max(latest, exit.getTimestamp());
                }
                if (latest < 0) return;
                ContentValues value = new ContentValues();
                value.put("key", LAST_FORCE_STOP);
                value.put("long_value", latest + 1);
                db.insertWithOnConflict("Preference", null, value, SQLiteDatabase.CONFLICT_REPLACE);
                Log.i("Parseh", "Removed from recent apps, not force-stopped: WorkManager keeps its jobs");
            }
        } catch (RuntimeException unreadable) {
            // WorkManager then decides as it would have: at worst it reschedules its jobs.
            Log.w("Parseh", "Could not read why Parseh last closed", unreadable);
        }
    }
}
