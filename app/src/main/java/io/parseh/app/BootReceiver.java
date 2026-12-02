// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** After the phone restarts: when Parseh left work open, a one-off job starts it (Android 15+ allows no
 *  data-sync foreground service from here, so WorkManager runs it, possibly a little after the start). */
public final class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) return;
        Resume.schedule(context, Resume.recorded(context));
    }
}
