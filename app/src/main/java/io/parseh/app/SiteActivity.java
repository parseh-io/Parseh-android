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
 * cookies, storage and cache never meet Parseh's pages; all of them are wiped when the view opens and when it ends.
 * The view has no bridge: nothing of the site's page can call the app or the device's Parseh.
 */
public final class SiteActivity extends Activity {
    static final String EXTRA_SOURCE = "io.parseh.app.site.source";
    static final String EXTRA_WORD = "io.parseh.app.site.word";
    static final String EXTRA_ANSWER = "io.parseh.app.site.answer";
    static final String EXTRA_NAME = "io.parseh.app.site.name";
    // How often the word's page is looked at while the person passes the check or the page draws its list.
    private static final int LOOK_MS = 700;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private SitePolicy policy;
    private WebView web;
    private String script;
    private boolean answered;
    private final Runnable look = this::look;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        // Below Android 9 a second process cannot have a WebView folder of its own: the app does not offer the view.
        if (android.os.Build.VERSION.SDK_INT < 28) { setResult(RESULT_CANCELED); finish(); return; }
        Intent asked = getIntent();
        String source = asked.getStringExtra(EXTRA_SOURCE), word = asked.getStringExtra(EXTRA_WORD);
        try {
            policy = new SitePolicy(source, word);
            script = asset("site_capture.js");
        } catch (IllegalArgumentException | IOException e) {
            setResult(RESULT_CANCELED);
            finish();
            return;
        }
        wipe(null);
        String name = asked.getStringExtra(EXTRA_NAME);
        setContentView(layout((name == null || name.isEmpty() ? "Dehkhoda" : name) + " · " + policy.word));
        if (policy.mainFrame(policy.start, false)) web.loadUrl(policy.start);
        handler.postDelayed(look, LOOK_MS);
        // Android 16 sends Back to this callback, not to onBackPressed, for an app that targets it.
        if (android.os.Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::close);
    }

    private ViewGroup layout(String title) {
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setFitsSystemWindows(true);
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        int pad = dp(8);
        bar.setPadding(dp(16), pad, pad, pad);
        TextView name = new TextView(this);
        name.setText(title);
        name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        name.setSingleLine(true);
        bar.addView(name, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        Button close = new Button(this);
        close.setText("\u2715");
        close.setContentDescription("Close");
        close.setOnClickListener(v -> close());
        bar.addView(close);
        column.addView(bar);

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);           // the site's check needs it
        s.setDomStorageEnabled(true);           // wiped with the rest
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setGeolocationEnabled(false);
        web.setBackgroundColor(Color.WHITE);
        web.setDownloadListener((url, agent, disposition, mime, length) -> { /* the view downloads nothing */ });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) { request.deny(); }
            @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback cb) {
                cb.invoke(origin, false, false);
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<android.net.Uri[]> files,
                                                       FileChooserParams params) { return false; }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                if (request.isForMainFrame()) return !policy.mainFrame(url, request.hasGesture());
                return policy.taken() || !policy.subresource(url);
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (!policy.taken() && policy.subresource(request.getUrl().toString())) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", null,
                        new ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageFinished(WebView view, String url) { look(); }
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                web = null;   // the renderer's WebView cannot be used again
                answer(SitePolicy.closed(policy.key, policy.word));
                return true;
            }
        });
        column.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        return column;
    }

    private void look() {
        handler.removeCallbacks(look);
        if (answered || web == null) return;
        String url = web.getUrl();
        web.evaluateJavascript(script, raw -> {
            if (answered) return;
            JSONObject answer = policy.capture(raw, url);
            if (answer != null) answer(answer);
            else handler.postDelayed(look, LOOK_MS);
        });
    }

    private void answer(JSONObject answer) {
        if (answered) return;
        answered = true;
        handler.removeCallbacks(look);
        setResult(RESULT_OK, new Intent().putExtra(EXTRA_ANSWER, answer.toString()));
        finish();
    }

    private void close() { answer(SitePolicy.closed(policy.key, policy.word)); }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { close(); }

    @Override protected void onDestroy() {
        handler.removeCallbacks(look);
        if (web != null) {
            web.stopLoading();
            web.clearHistory();
            web.clearCache(true);
            web.clearFormData();
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        wipe(null);
        super.onDestroy();
    }

    // Nothing of the site is kept beyond the view: this process's WebView folder is the view's alone.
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
