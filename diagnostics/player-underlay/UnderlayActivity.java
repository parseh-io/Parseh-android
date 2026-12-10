// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.content.Context;
import android.graphics.Color;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Two stacked WebViews: the loopback page on top with a see-through box, the player page underneath,
 * loaded with the app's ID as its base URL. A container hands each gesture to one of them.
 */
public class UnderlayActivity extends Activity {
    static final String TAG = "PlayerUnderlay";
    WebView main, player;
    String appId;
    final Rect box = new Rect();
    final List<Rect> over = new ArrayList<>();
    final Handler handler = new Handler(Looper.getMainLooper());

    /** Decides at the finger's first touch which WebView gets the whole gesture. */
    class Route extends FrameLayout {
        View target;

        Route(Context context) { super(context); }

        @Override public boolean dispatchTouchEvent(MotionEvent ev) {
            if (ev.getActionMasked() == MotionEvent.ACTION_DOWN) {
                int x = Math.round(ev.getX()), y = Math.round(ev.getY());
                boolean covered = false;
                for (Rect r : over) covered |= r.contains(x, y);
                target = box.contains(x, y) && !covered ? player : main;
                Log.i(TAG, "route down " + x + "," + y + " -> " + (target == player ? "player" : "main"));
            }
            if (target == null) return false;
            MotionEvent copy = MotionEvent.obtain(ev);
            copy.offsetLocation(-target.getLeft(), -target.getTop());
            boolean handled = target.dispatchTouchEvent(copy);
            copy.recycle();
            int action = ev.getActionMasked();
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) target = null;
            return handled;
        }
    }

    static WebResourceResponse notFound() {
        return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", Collections.<String, String>emptyMap(),
                new ByteArrayInputStream(new byte[0]));
    }

    void secure(WebSettings s) {
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setSupportMultipleWindows(false);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        // The probe is read through the DevTools protocol. A release build never enables this.
        WebView.setWebContentsDebuggingEnabled(true);
        appId = getPackageName().toLowerCase(Locale.ROOT);
        final String url = getIntent().getStringExtra("url");
        final Uri origin = Uri.parse(url);
        if (!"http".equals(origin.getScheme()) || !"127.0.0.1".equals(origin.getHost())) {
            throw new IllegalArgumentException("The top page must be a loopback HTTP page");
        }
        Route root = new Route(this);

        player = new WebView(this);
        secure(player.getSettings());
        player.setWebChromeClient(new WebChromeClient());
        player.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                String host = u.getHost() == null ? "" : u.getHost().toLowerCase(Locale.ROOT);
                if (host.equals(appId)) {
                    Log.i(TAG, "app-host request answered 404 in the app: " + req.getMethod() + " " + u
                            + " mainFrame=" + req.isForMainFrame());
                    return notFound();
                }
                if (host.equals("www.youtube.com") && u.getPath() != null && u.getPath().startsWith("/embed/")) {
                    Map<String, String> h = req.getRequestHeaders();
                    Log.i(TAG, "embed request seen by the WebView: " + u + " headers=" + new JSONObject(h));
                }
                return null;
            }

            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                if (!req.isForMainFrame()) return false;
                Log.i(TAG, "player main-frame navigation cancelled: " + req.getUrl());
                return true;
            }
        });

        main = new WebView(this);
        secure(main.getSettings());
        main.setBackgroundColor(Color.TRANSPARENT);
        main.setWebChromeClient(new WebChromeClient());
        main.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                return req.isForMainFrame() && !("http".equals(u.getScheme())
                        && origin.getAuthority().equals(u.getAuthority()));
            }
        });

        root.addView(player, new FrameLayout.LayoutParams(1, 1));
        root.addView(main, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);

        player.loadDataWithBaseURL("https://" + appId + "/", asset("player.html"), "text/html", "UTF-8", null);
        main.loadUrl(url);
        Log.i(TAG, "base URL https://" + appId + "/ provider " + WebView.getCurrentWebViewPackage().packageName
                + " " + WebView.getCurrentWebViewPackage().versionName);
        handler.post(this::follow);
    }

    String asset(String name) {
        try (InputStream in = getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception ex) {
            throw new RuntimeException(ex);
        }
    }

    Rect toPixels(JSONObject r, float d) {
        return new Rect(Math.round((float) r.optDouble("x") * d), Math.round((float) r.optDouble("y") * d),
                Math.round((float) (r.optDouble("x") + r.optDouble("w")) * d),
                Math.round((float) (r.optDouble("y") + r.optDouble("h")) * d));
    }

    /** Lays the player out under the page's box, as the page reports it, twice a second. */
    void follow() {
        if (isDestroyed()) return;
        main.evaluateJavascript("window.layout ? JSON.stringify(window.layout()) : ''", raw -> {
            try {
                String text = new JSONArray("[" + raw + "]").getString(0);
                if (text.isEmpty()) return;
                JSONObject l = new JSONObject(text);
                float d = getResources().getDisplayMetrics().density;
                Rect b = toPixels(l.getJSONObject("box"), d);
                over.clear();
                JSONArray o = l.getJSONArray("over");
                for (int i = 0; i < o.length(); i++) over.add(toPixels(o.getJSONObject(i), d));
                if (!b.equals(box)) {
                    box.set(b);
                    FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(b.width(), b.height());
                    p.leftMargin = b.left;
                    p.topMargin = b.top;
                    player.setLayoutParams(p);
                    int[] at = new int[2];
                    main.getLocationOnScreen(at);
                    Log.i(TAG, "box px " + b.toShortString() + " screen " + (at[0] + b.centerX()) + ","
                            + (at[1] + b.centerY()) + " over " + over + " offset " + at[0] + "," + at[1]);
                }
            } catch (Exception ex) {
                Log.w(TAG, "layout " + ex);
            }
        });
        handler.postDelayed(this::follow, 500);
    }

    @Override protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        player.destroy();
        main.destroy();
        super.onDestroy();
    }
}
