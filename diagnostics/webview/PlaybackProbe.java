// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.os.ParcelFileDescriptor;

import java.io.InputStream;
import android.webkit.WebView;

import org.json.JSONObject;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

public class PlaybackProbe extends Instrumentation {
    private Bundle args;
    private ProbeActivity activity;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        args = arguments;
        start();
    }

    // Read Parseh's own handle, error message and YouTube frame. Never replace its player or the iframe.
    private JSONObject sample() throws Exception {
        String script = "(function(){var p=window.ParsehPlayer,e=document.querySelector('#novid'),"
                + "b=document.querySelector('iframe#yt'),r=b&&b.getBoundingClientRect();return {"
                + "url:location.href,app:document.documentElement.dataset.app,kind:p&&p.kind(),"
                + "ready:!!p&&p.ready(),playing:!!p&&!p.paused(),time:p&&p.time(),"
                + "notice:e&&!e.hidden?e.innerText:'',x:r?(r.left+r.width/2)/innerWidth:-1,"
                + "y:r?(r.top+r.height/2)/innerHeight:-1}})()";
        ArrayBlockingQueue<String> result = new ArrayBlockingQueue<>(1);
        runOnMainSync(() -> activity.web.evaluateJavascript(script, result::offer));
        String raw = result.poll(5, TimeUnit.SECONDS);
        return raw == null || raw.equals("null") ? new JSONObject() : new JSONObject(raw);
    }

    // A real Android touch supplies user activation to the embedded video's play button.
    private void tap(double x, double y) throws Exception {
        float[] location = new float[2];
        runOnMainSync(() -> {
            int[] offset = new int[2];
            activity.web.getLocationOnScreen(offset);
            location[0] = offset[0] + (float) (x * activity.web.getWidth());
            location[1] = offset[1] + (float) (y * activity.web.getHeight());
        });
        String command = "input tap " + Math.round(location[0]) + " " + Math.round(location[1]);
        try (InputStream output = new ParcelFileDescriptor.AutoCloseInputStream(
                getUiAutomation().executeShellCommand(command))) {
            while (output.read() != -1) { /* Wait for Android to deliver both events. */ }
        }
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        String outcome = "FAIL";
        try {
            String url = args.getString("url");
            Intent intent = new Intent(getTargetContext(), ProbeActivity.class).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    .putExtra("url", url).putExtra("key", args.getString("key"));
            activity = (ProbeActivity) startActivitySync(intent);
            PackageInfo provider = WebView.getCurrentWebViewPackage();
            result.putString("provider", provider.packageName + " " + provider.versionName);
            result.putString("device", Build.MODEL + " API " + Build.VERSION.SDK_INT);
            boolean tapped = false;
            double firstPlaying = -1;
            long until = SystemClock.elapsedRealtime() + 90000;
            while (SystemClock.elapsedRealtime() < until) {
                JSONObject state = sample();
                result.putString("player", state.toString());
                if (url.equals(state.optString("url")) && "android".equals(state.optString("app"))
                        && "youtube".equals(state.optString("kind")) && state.optBoolean("ready")) {
                    double x = state.optDouble("x", -1), y = state.optDouble("y", -1);
                    if (!tapped && x > 0 && x < 1 && y > 0 && y < 1) {
                        tap(x, y);
                        tapped = true;
                    }
                    if (tapped && activity.transportError.isEmpty() && state.optString("notice")
                            .contains("the owner of this video does not allow it to be played outside YouTube")) {
                        // Parseh exposes this text for YouTube player errors 101 and 150.
                        outcome = "REFUSED";
                        break;
                    }
                    if (tapped && state.optBoolean("playing")) {
                        double time = state.getDouble("time");
                        if (firstPlaying < 0) firstPlaying = time;
                        if (time - firstPlaying >= 1.0) {
                            result.putString("playhead", firstPlaying + " -> " + time);
                            outcome = "PASS";
                            break;
                        }
                    }
                }
                SystemClock.sleep(500);
            }
            result.putString("gesture", tapped ? "tapped the YouTube frame" : "not reached");
            result.putString("transport", activity.transportError);
        } catch (Exception ex) {
            result.putString("error", ex.toString());
        }
        result.putString("playback", outcome);
        finish("PASS".equals(outcome) ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
