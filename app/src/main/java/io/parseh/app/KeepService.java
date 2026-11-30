// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Service;
import android.content.Intent;
import android.os.Binder;
import android.os.IBinder;

/**
 * Runs in the app's main process and does nothing. While Parseh is kept in recent apps, the engine's
 * foreground service binds it, which gives this process (the page and its WebView) the same importance,
 * so Android does not reclaim the page while the person is in another app.
 */
public final class KeepService extends Service {
    private final IBinder binder = new Binder();
    @Override public IBinder onBind(Intent intent) { return binder; }
}
