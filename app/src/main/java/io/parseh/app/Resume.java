// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.Context;
import android.util.AtomicFile;
import android.util.Log;

import androidx.work.Constraints;
import androidx.work.ExistingWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.WorkManager;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

/**
 * Work Parseh left open (a0.7.5): jobs a computer has taken, a film's upload, the queue of fetches, a backup's
 * load. The engine records Parseh's GET /__work/pending in a small file; after the phone restarts, and when the
 * hourly sync ends with work still waiting, a one-off job (ResumeWorker) starts Parseh so it goes on with it.
 */
final class Resume {
    private Resume() {}
    static final String WORK = "parseh-resume";

    private static AtomicFile file(Context context) {
        return new AtomicFile(new File(context.getNoBackupFilesDir(), "resume.json"));
    }

    /** In :engine: what Parseh says waits to be resumed. A Parseh before a0.7.5 answers 404: nothing waits. */
    static JSONObject ask(Engine.Endpoint endpoint) throws Exception {
        try {
            JSONObject answer = endpoint.request("/__work/pending", null, 10_000);
            return new JSONObject().put("pending", Math.max(0, answer.optInt("pending")))
                    .put("needs_unmetered", answer.optBoolean("needs_unmetered"));
        } catch (Engine.Status missing) {
            if (missing.code == 404) return new JSONObject().put("pending", 0).put("needs_unmetered", false);
            throw missing;
        }
    }

    static synchronized void record(Context context, JSONObject pending) {
        AtomicFile file = file(context);
        FileOutputStream out = null;
        try {
            out = file.startWrite();
            out.write(pending.put("at", System.currentTimeMillis()).toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(out);
        } catch (Exception error) {
            if (out != null) file.failWrite(out);
            Log.w("Parseh", "Could not record the work waiting to be resumed", error);
        }
    }

    static synchronized JSONObject recorded(Context context) {
        try {
            return new JSONObject(new String(file(context).readFully(), StandardCharsets.UTF_8));
        } catch (Exception none) {
            return new JSONObject();
        }
    }

    /** A one-off start of Parseh when work waits: on any network, or Wi-Fi only when every waiting task needs it. */
    static void schedule(Context context, JSONObject pending) {
        if (pending.optInt("pending") <= 0) return;
        Constraints constraints = new Constraints.Builder().setRequiredNetworkType(
                pending.optBoolean("needs_unmetered") ? NetworkType.UNMETERED : NetworkType.CONNECTED).build();
        OneTimeWorkRequest request = new OneTimeWorkRequest.Builder(ResumeWorker.class)
                .setConstraints(constraints).build();
        WorkManager.getInstance(context).enqueueUniqueWork(WORK, ExistingWorkPolicy.REPLACE, request);
        Log.i("Parseh", "Resuming Parseh's open work when the network allows: " + pending);
    }
}
