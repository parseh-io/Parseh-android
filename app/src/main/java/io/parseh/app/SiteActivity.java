// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebViewDatabase;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/**
 * The site's own page of one word, for an online dictionary a program cannot read (Parseh's docs/dictionary.md,
 * "Online dictionaries"; Dehkhoda). The person sees the site's page and passes its check if one appears; when the
 * word's page holds the entries or "No results found.", its main content is taken once (site_capture.js) and handed to
 * the page that asked, and the view closes. The limits are SitePolicy's.
 *
 * It runs in a process of its own (`:site`) with a WebView data folder of its own (ParsehApplication), so the site's
 * cookies, storage and cache never meet Parseh's pages. The cookies and storage are kept from one view to the next
 * within one run of the app and a day (SitePolicy.keepStore), so a check passed once is not met at every word; the
 * cache, form data, history and HTTP authentication go at every close.
 * The view has no bridge: nothing of the site's page can call the app or the device's Parseh.
 */
public final class SiteActivity extends Activity {
    static final String EXTRA_SOURCE = "io.parseh.app.site.source";
    static final String EXTRA_WORD = "io.parseh.app.site.word";
    static final String EXTRA_ANSWER = "io.parseh.app.site.answer";
    static final String EXTRA_NAME = "io.parseh.app.site.name";
    static final String EXTRA_COLOR = "io.parseh.app.site.color";   // the page colour Parseh shows
    // How often the word's page is looked at while the person passes the check or the page draws its list.
    private static final int LOOK_MS = 700;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private volatile SitePolicy policy;   // shouldInterceptRequest reads it on the WebView's own thread
    private String source, word;
    private WebView web;
    private String script;
    private boolean answered;
    private final Runnable look = this::look;
    private final Runnable giveUp = this::giveUp;
    private long opened;
    private LinearLayout column;
    private static final int SEPIA = 0xffece5d4;
    private int ink = Color.BLACK;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        // Below Android 9 a second process cannot have a WebView folder of its own: the app does not offer the view.
        if (android.os.Build.VERSION.SDK_INT < 28) { setResult(RESULT_CANCELED); finish(); return; }
        Intent asked = getIntent();
        source = asked.getStringExtra(EXTRA_SOURCE);
        word = asked.getStringExtra(EXTRA_WORD);
        try {
            new SitePolicy(source, word);   // refused here, before anything is shown
            script = asset("site_capture.js");
        } catch (IllegalArgumentException | IOException e) {
            setResult(RESULT_CANCELED);
            finish();
            return;
        }
        String name = asked.getStringExtra(EXTRA_NAME);
        setContentView(layout((name == null || name.isEmpty() ? "Dehkhoda" : name) + " · " + word.trim()));
        opened = android.os.SystemClock.elapsedRealtime();
        handler.postDelayed(giveUp, SitePolicy.GIVE_UP_MS);
        // The store is kept from the last view only within this run of the app and a day (SitePolicy.keepStore);
        // otherwise it is wiped here, in the view's own process, before anything loads.
        app = read(SitePolicy.GENERATION_FILE);
        long now = System.currentTimeMillis();
        JSONObject last = null;
        try { String r = read(STORE); if (r != null) last = new JSONObject(r); } catch (org.json.JSONException ignored) { }
        boolean keep = last != null && SitePolicy.keepStore(last.optString("generation", null), app,
                last.optLong("closedAt", -1), now);
        Runnable go = () -> {
            // A debug build may stand a fixture in for the site (SiteFixture); a release build has none. Asked off the
            // main thread: the debug stand-in must answer its canary first, and anything else loads nothing.
            new Thread(() -> {
                String[] standIn;
                try { standIn = SiteFixture.origins(getApplicationContext()); }
                catch (IOException e) {
                    runOnUiThread(() -> answer(unreadable()));
                    return;
                }
                runOnUiThread(() -> begin(standIn));
            }, "site-view").start();
        };
        if (keep) { remember(); go.run(); }
        else wipe(() -> { remember(); go.run(); });
        // Android 16 sends Back to this callback, not to onBackPressed, for an app that targets it.
        if (android.os.Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::close);
    }

    private void begin(String[] standIn) {
        if (answered || web == null || isFinishing()) return;
        policy = standIn == null ? new SitePolicy(source, word) : new SitePolicy(source, word, standIn[0], standIn[1]);
        if (policy.navigation(policy.start, true, false)) web.loadUrl(policy.start);
        handler.postDelayed(look, LOOK_MS);
    }

    private JSONObject unreadable() {
        JSONObject o = SitePolicy.closed(source, word);
        try { o.put("state", "unreadable"); } catch (org.json.JSONException ignored) { /* a fixed key */ }
        return o;
    }

    private ViewGroup layout(String title) {
        column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setFitsSystemWindows(true);
        int color = getIntent().getIntExtra(EXTRA_COLOR, SEPIA);
        boolean light = Color.luminance(color) >= 0.18;   // MainActivity.paint's line
        ink = light ? Color.BLACK : Color.WHITE;
        column.setBackgroundColor(color);
        getWindow().setStatusBarColor(color);
        getWindow().setNavigationBarColor(color);
        View decor = getWindow().getDecorView();
        int bars = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        decor.setSystemUiVisibility(light ? decor.getSystemUiVisibility() | bars : decor.getSystemUiVisibility() & ~bars);
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        int pad = dp(8);
        bar.setPadding(dp(16), pad, pad, pad);
        TextView name = new TextView(this);
        name.setText(title);
        name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        name.setSingleLine(true);
        name.setTextColor(ink);
        bar.addView(name, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        Button close = new Button(this, null, android.R.attr.borderlessButtonStyle);
        close.setTextColor(ink);
        close.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        close.setMinimumWidth(dp(48));
        close.setMinimumHeight(dp(48));
        close.setText("\u2715");
        close.setContentDescription("Close");
        close.setOnClickListener(v -> close());
        bar.addView(close);
        column.addView(bar);

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);           // the site's check needs it
        s.setDomStorageEnabled(true);           // the view's own, kept as its cookies are
        s.setAllowFileAccess(SitePolicy.FILE_ACCESS);
        s.setAllowContentAccess(SitePolicy.CONTENT_ACCESS);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(SitePolicy.MULTIPLE_WINDOWS);
        s.setJavaScriptCanOpenWindowsAutomatically(SitePolicy.OPEN_WINDOWS);
        s.setGeolocationEnabled(SitePolicy.GEOLOCATION);
        // The view's own store takes a check widget's cookies; Parseh's WebView never sets this (the default: off).
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, SitePolicy.THIRD_PARTY_COOKIES);
        web.setBackgroundColor(Color.WHITE);
        // The view downloads nothing: a download the page asks for is dropped (SitePolicy.DOWNLOADS).
        web.setDownloadListener((url, agent, disposition, mime, length) -> { });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                if (SitePolicy.PERMISSIONS_GRANTED.length == 0) request.deny();
            }
            @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback cb) {
                cb.invoke(origin, SitePolicy.GEOLOCATION, false);
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<android.net.Uri[]> files,
                                                       FileChooserParams params) { return SitePolicy.FILE_CHOOSER; }
            @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture,
                                                    android.os.Message message) { return SitePolicy.NEW_WINDOW; }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return policy == null || !policy.navigation(request.getUrl().toString(), request.isForMainFrame(),
                        request.hasGesture());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                SitePolicy p = policy;   // read on the WebView's own thread
                String url = request.getUrl().toString();
                // The top page's request, a POST included, is held to the site's own host as its navigation is.
                if (p != null && (request.isForMainFrame() ? p.mainRequest(url) : p.subresource(url))) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", null,
                        new ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageFinished(WebView view, String url) { look(); }
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                web = null;   // the renderer's WebView cannot be used again
                answer(unreadable());
                return true;
            }
        });
        column.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        return column;
    }

    private void look() {
        handler.removeCallbacks(look);
        if (answered || web == null || policy == null) return;
        String url = web.getUrl();
        web.evaluateJavascript(script, raw -> {
            if (answered) return;
            JSONObject answer = policy.capture(raw, url);
            if (answer != null) answer(answer);
            else handler.postDelayed(look, LOOK_MS);
        });
    }

    // Neither the list nor "No results found." in time: the site's page goes, a plain line stays with the ✕.
    private void giveUp() {
        if (answered) return;
        SitePolicy p = policy;
        long elapsed = android.os.SystemClock.elapsedRealtime() - opened;
        if (p != null && !p.overdue(elapsed)) {
            if (!p.taken()) handler.postDelayed(giveUp, Math.max(1000, p.remaining(elapsed)));
            return;
        }
        handler.removeCallbacks(look);
        if (web != null) {
            web.stopLoading();
            column.removeView(web);
            web.destroy();
            web = null;
        }
        TextView line = new TextView(this);
        line.setText("The dictionary's entry did not appear. Close this with \u2715 and press again.");
        line.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        line.setTextColor(ink);
        line.setPadding(dp(24), dp(24), dp(24), dp(24));
        column.addView(line, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        gaveUp = true;
    }

    private boolean gaveUp;

    // A touch or a key inside the view moves the give-up (SitePolicy.touched): a person solving a check is not cut off.
    @Override public boolean dispatchTouchEvent(android.view.MotionEvent event) {
        if (event.getActionMasked() == android.view.MotionEvent.ACTION_DOWN) touch();
        return super.dispatchTouchEvent(event);
    }

    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event) {
        if (event.getAction() == android.view.KeyEvent.ACTION_DOWN) touch();
        return super.dispatchKeyEvent(event);
    }

    private void touch() {
        SitePolicy p = policy;
        if (p != null && !p.taken()) p.touched(android.os.SystemClock.elapsedRealtime() - opened);
    }

    private void answer(JSONObject answer) {
        if (answered) return;
        answered = true;
        handler.removeCallbacks(look);
        handler.removeCallbacks(giveUp);
        setResult(RESULT_OK, new Intent().putExtra(EXTRA_ANSWER, answer.toString()));
        finish();
    }

    private void close() {
        answer(gaveUp ? unreadable() : SitePolicy.closed(source, word == null ? null : word.trim()));
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { close(); }

    @Override protected void onDestroy() {
        handler.removeCallbacks(look);
        handler.removeCallbacks(giveUp);
        if (web != null) {
            web.stopLoading();
            web.clearHistory();
            web.clearCache(true);
            web.clearFormData();
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        // The cookies and storage stay for the next view (SitePolicy.keepStore); HTTP authentication never does.
        WebViewDatabase.getInstance(this).clearHttpAuthUsernamePassword();
        CookieManager.getInstance().flush();
        remember();
        super.onDestroy();
    }

    private static final String STORE = "site-store.json";
    private String app;   // the main process's generation, read at the open

    /** The store now belongs to this run of the app; the time is the last view's, for the day's limit. */
    private void remember() {
        if (app == null) return;
        try {
            java.nio.file.Files.write(new java.io.File(getFilesDir(), STORE).toPath(), new JSONObject()
                    .put("generation", app).put("closedAt", System.currentTimeMillis()).toString()
                    .getBytes(StandardCharsets.UTF_8));
        } catch (IOException | org.json.JSONException ignored) { /* no record: the next view wipes */ }
    }

    private String read(String name) {
        try {
            return new String(java.nio.file.Files.readAllBytes(new java.io.File(getFilesDir(), name).toPath()),
                    StandardCharsets.UTF_8).trim();
        } catch (IOException e) {
            return null;
        }
    }

    // This process's WebView folder is the view's alone: what is wiped here never was Parseh's.
    private void wipe(Runnable then) {
        WebStorage.getInstance().deleteAllData();
        WebViewDatabase.getInstance(this).clearHttpAuthUsernamePassword();
        CookieManager cookies = CookieManager.getInstance();
        cookies.removeAllCookies(gone -> {
            cookies.flush();
            if (then != null) then.run();
        });
    }

    private String asset(String name) throws IOException {
        StringBuilder text = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(getAssets().open(name),
                StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) text.append(line).append('\n');
        }
        return text.toString();
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}
