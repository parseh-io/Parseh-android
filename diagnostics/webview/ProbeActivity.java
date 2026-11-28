// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class ProbeActivity extends Activity {
    WebView web;
    volatile String transportError = "";

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        String url = getIntent().getStringExtra("url");
        Uri origin = Uri.parse(url);
        if (!"http".equals(origin.getScheme()) || !"127.0.0.1".equals(origin.getHost())) {
            throw new IllegalArgumentException("The gate requires a loopback HTTP page");
        }
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri uri = req.getUrl();
                return req.isForMainFrame() && !("http".equals(uri.getScheme())
                        && origin.getAuthority().equals(uri.getAuthority()));
            }

            private boolean relevant(WebResourceRequest req) {
                String host = req.getUrl().getHost();
                return req.isForMainFrame() || "www.youtube.com".equals(host)
                        || (host != null && host.endsWith(".googlevideo.com"));
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (relevant(req)) transportError = req.getUrl().getHost() + req.getUrl().getPath()
                        + " " + err.getDescription();
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest req, WebResourceResponse resp) {
                if (relevant(req)) transportError = req.getUrl().getHost() + req.getUrl().getPath()
                        + " HTTP " + resp.getStatusCode();
            }
        });
        setContentView(web);
        String key = getIntent().getStringExtra("key");
        CookieManager.getInstance().setCookie(url, "parseh_app_key=" + key
                + "; Path=/; HttpOnly; SameSite=Strict", ok -> { if (ok) web.loadUrl(url); });
    }
}
