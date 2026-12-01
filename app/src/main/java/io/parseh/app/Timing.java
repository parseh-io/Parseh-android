// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.os.SystemClock;
import android.util.Log;

/** Debug builds only: startup and back-key marks for tests/android/responsive.py, on the elapsedRealtime clock. */
final class Timing {
    private Timing() {}

    static void mark(String what) {
        if (BuildConfig.DEBUG)
            Log.i("ParsehTiming", what + " " + String.format(java.util.Locale.ROOT, "%.3f",
                    SystemClock.elapsedRealtime() / 1000.0) + " " + System.currentTimeMillis());
    }

    static void processStarted(String which) {
        if (BuildConfig.DEBUG)
            Log.i("ParsehTiming", which + "-process " + String.format(java.util.Locale.ROOT, "%.3f",
                    android.os.Process.getStartElapsedRealtime() / 1000.0));
    }
}
