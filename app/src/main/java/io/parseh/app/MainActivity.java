// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.webkit.WebSettingsCompat;
import androidx.webkit.WebViewFeature;

import java.io.ByteArrayInputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Locale;

public class MainActivity extends ComponentActivity {
    private FrameLayout root;
    private LinearLayout splash;
    private TextView status;
    private ProgressBar progress;
    private WebView web;
    private AndroidBridge bridge;
    private FileDoors files;
    private Engine.Lease lease, warmLease;
    private final android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable endGrace = () -> {
        if (warmLease != null) warmLease.close();
        warmLease = null;
    };
    Engine.Endpoint endpoint;
    private String webOrigin, destination;
    private boolean connected, resumed, didPause, backInFlight;
    private final ArrayList<Runnable> afterConnect = new ArrayList<>();
    private View fullscreen;
    private WebChromeClient.CustomViewCallback fullCallback;
    private PermissionRequest micRequest;
    private Insets bars = Insets.NONE;
    private int keyboard;
    private Runnable cameraGranted, cameraDenied;
    private final ActivityResultLauncher<String> askMic = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> answerMic(ok));
    private final ActivityResultLauncher<String> askCamera = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> {
                Runnable action = ok ? cameraGranted : cameraDenied;
                cameraGranted = cameraDenied = null;
                if (action != null) action.run();
            });
    private final ActivityResultLauncher<String> askNotify = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ignored -> {});

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 29) {
            getWindow().setStatusBarContrastEnforced(false);
            getWindow().setNavigationBarContrastEnforced(false);
        }
        files = new FileDoors(this, state);
        root = new FrameLayout(this);
        splash = new LinearLayout(this);
        splash.setOrientation(LinearLayout.VERTICAL);
        splash.setGravity(Gravity.CENTER);
        splash.setClickable(true);
        splash.setBackgroundColor(Color.WHITE);
        progress = new ProgressBar(this);
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setPadding(32, 24, 32, 24);
        status.setTextColor(Color.BLACK);
        splash.addView(progress);
        splash.addView(status);
        root.addView(splash);
        setContentView(root);
        systemColor("#ffffff");
        destination = state == null ? intentPath(getIntent()) : null;

        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            keyboard = insets.getInsets(WindowInsetsCompat.Type.ime()).bottom;
            // The viewport shrinks once for the IME. Other insets stay inside the edge-to-edge page.
            if (web != null) {
                FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) web.getLayoutParams();
                if (lp.bottomMargin != keyboard) {
                    lp.bottomMargin = keyboard;
                    web.setLayoutParams(lp);
                }
            }
            deliverInsets();
            return insets;
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() { back(); }
        });
    }

    @Override protected void onStart() {
        super.onStart();
        connect();
        handler.removeCallbacks(endGrace);
        endGrace.run();  // Our new foreground binding took over before the old one was released.
    }

    private void connect() {
        if (lease != null) return;
        splash.setVisibility(View.VISIBLE);
        progress.setVisibility(View.VISIBLE);
        status.setText("Starting Parseh…");
        status.setOnClickListener(null);
        Background.schedule(this);
        Engine.Lease starting = Engine.connect(this);
        lease = starting;
        starting.disconnected.thenRun(() -> runOnUiThread(() -> {
            if (lease != starting || isFinishing() || isDestroyed()) return;
            if (destination == null) destination = getPreferences(MODE_PRIVATE).getString("page", "/");
            connected = false;
            lease = null;
            starting.close();
            connect();
        }));
        starting.ready.whenComplete((server, error) -> runOnUiThread(() -> {
            if (starting != lease || isDestroyed()) return;
            if (error != null) { failed(error); return; }
            try {
                endpoint = server;
                boolean reload = !server.origin.equals(webOrigin);
                if (reload) createWebView(server.origin);
                CookieManager.getInstance().setCookie(server.origin, "parseh_app_key=" + server.key
                        + "; Path=/; HttpOnly; SameSite=Strict", ok -> {
                    if (lease != starting) return;
                    if (!ok) { failed(new IllegalStateException("WebView refused the launch cookie")); return; }
                    connected = true;
                    splash.setVisibility(View.GONE);
                    if (reload || destination != null) {
                        String path = destination != null ? destination
                                : getPreferences(MODE_PRIVATE).getString("page", "/");
                        destination = null;
                        web.loadUrl(server.origin + (validPath(path) ? path : "/"));
                    } else resumePage();
                    for (Runnable action : new ArrayList<>(afterConnect)) action.run();
                    afterConnect.clear();
                    starting.sync();
                });
            } catch (Exception e) { failed(e); }
        }));
    }

    private void failed(Throwable cause) {
        if (lease != null) lease.close();
        lease = null;
        connected = false;
        splash.setVisibility(View.VISIBLE);
        progress.setVisibility(View.GONE);
        while (cause.getCause() != null) cause = cause.getCause();
        status.setText("Parseh could not start.\n" + cause.getMessage() + "\n\nTap to retry");
        status.setOnClickListener(v -> connect());
    }

    private void createWebView(String origin) throws Exception {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)
                || !WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT))
            throw new IllegalStateException("Update Android System WebView to open Parseh.");
        if (web != null) disposeWebView();
        webOrigin = origin;
        web = new WebView(this);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportMultipleWindows(false);
        if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING))
            WebSettingsCompat.setAlgorithmicDarkeningAllowed(settings, false);
        if (Build.VERSION.SDK_INT >= 29) web.setForceDarkAllowed(false);
        CookieManager.getInstance().setAcceptCookie(true);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri target = req.getUrl();
                if (sameOrigin(target)) return false;
                if (req.isForMainFrame()) {
                    openOutside(target);
                    return true;
                }
                return reservedLocalhost(target);
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                if (reservedLocalhost(req.getUrl()) && !sameOrigin(req.getUrl()))
                    return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden", null,
                            new ByteArrayInputStream(new byte[0]));
                return null;
            }
            @Override public void doUpdateVisitedHistory(WebView view, String url, boolean reload) {
                rememberPage(url);
            }
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                if (bridge != null) bridge.nextDocument();
            }
            @Override public void onPageFinished(WebView view, String url) { deliverInsets(); }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams p) {
                return files.pick(cb, p);
            }
            @Override public void onPermissionRequest(PermissionRequest request) {
                if (!sameOrigin(request.getOrigin()) || !Arrays.asList(request.getResources())
                        .contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE) || micRequest != null) {
                    request.deny(); return;
                }
                micRequest = request;
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
                    answerMic(true);
                else askMic.launch(Manifest.permission.RECORD_AUDIO);
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) {
                if (micRequest == request) micRequest = null;
            }
            @Override public void onShowCustomView(View view, CustomViewCallback cb) {
                if (fullscreen != null) { cb.onCustomViewHidden(); return; }
                fullscreen = view;
                fullCallback = cb;
                root.addView(view);
                web.setVisibility(View.INVISIBLE);
                WindowInsetsControllerCompat ctl = WindowCompat.getInsetsController(getWindow(), root);
                ctl.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                ctl.hide(WindowInsetsCompat.Type.systemBars());
            }
            @Override public void onHideCustomView() { leaveFullscreen(); }
        });
        bridge = new AndroidBridge(this, web, origin);
        web.setDownloadListener((url, agent, disposition, mime, length) -> {
            Uri u = Uri.parse(url);
            if (sameOrigin(u)) bridge.download(url, disposition, mime);
            else openOutside(u);
        });
        root.addView(web, 0, new FrameLayout.LayoutParams(-1, -1));
        ViewCompat.requestApplyInsets(root);
    }

    private void leaveFullscreen() {
        if (fullscreen == null) return;
        root.removeView(fullscreen);
        fullscreen = null;
        web.setVisibility(View.VISIBLE);
        WindowCompat.getInsetsController(getWindow(), root).show(WindowInsetsCompat.Type.systemBars());
        WebChromeClient.CustomViewCallback cb = fullCallback;
        fullCallback = null;
        cb.onCustomViewHidden();
    }

    private void back() {
        if (web == null || !connected) { finish(); return; }
        if (backInFlight) return;
        backInFlight = true;
        WebView current = web;
        current.evaluateJavascript("!!(window.ParsehPage && ParsehPage.onBack())", took -> {
            backInFlight = false;
            if (current != web || "true".equals(took)) return;
            if (fullscreen != null) leaveFullscreen();
            else if (current.canGoBack()) current.goBack();
            else finish();
        });
    }

    private void answerMic(boolean granted) {
        PermissionRequest req = micRequest;
        micRequest = null;
        if (req == null) return;
        if (granted && sameOrigin(req.getOrigin())) req.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
        else req.deny();
    }

    void camera(Runnable granted, Runnable denied) {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) granted.run();
        else if (cameraGranted != null) denied.run();
        else {
            cameraGranted = granted;
            cameraDenied = denied;
            askCamera.launch(Manifest.permission.CAMERA);
        }
    }

    boolean needsJobPermission() {
        return Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED && !getPreferences(MODE_PRIVATE).getBoolean("askedJobs", false);
    }

    boolean jobSent() {
        if (!needsJobPermission()) return true;
        if (!resumed) return false;
        askNotify.launch(Manifest.permission.POST_NOTIFICATIONS);
        getPreferences(MODE_PRIVATE).edit().putBoolean("askedJobs", true).apply();
        return true;
    }

    FileDoors files() { return files; }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        files.saveState(out);
    }
    void restoreExport(String source, Uri destination) {
        afterConnect(() -> bridge.restoreExport(source, destination));
    }

    void afterConnect(Runnable callback) {
        if (connected) callback.run();
        else afterConnect.add(callback);
    }

    void systemColor(String color) {
        try {
            int rgb = Color.parseColor(color);
            boolean light = Color.luminance(rgb) >= 0.18;
            WindowInsetsControllerCompat ctl = WindowCompat.getInsetsController(getWindow(), root);
            ctl.setAppearanceLightStatusBars(light);
            ctl.setAppearanceLightNavigationBars(light);
            root.setBackgroundColor(rgb);
        } catch (IllegalArgumentException ignored) {}
    }

    void deliverInsets() {
        if (web == null || !connected) return;
        web.evaluateJavascript("if(window.ParsehPage) { var d=window.devicePixelRatio||1;"
                + "ParsehPage.setInsets({top:" + bars.top + "/d,right:" + bars.right + "/d,bottom:"
                + (keyboard > 0 ? 0 : bars.bottom) + "/d,left:" + bars.left
                + "/d}); }", null);
    }

    static boolean validPath(String path) {
        return path != null && path.startsWith("/") && !path.startsWith("//")
                && path.indexOf('\\') == -1 && path.chars().noneMatch(c -> c < 32 || c == 127);
    }
    boolean sameOrigin(Uri uri) {
        return endpoint != null && "http".equals(uri.getScheme())
                && ("http://" + uri.getEncodedAuthority()).equals(endpoint.origin);
    }
    private static boolean reservedLocalhost(Uri uri) {
        return "127.0.0.1".equals(uri.getHost()) || "localhost".equalsIgnoreCase(uri.getHost());
    }

    private void openOutside(Uri uri) {
        String scheme = uri.getScheme();
        if (scheme == null || reservedLocalhost(uri) || Arrays.asList("file", "content", "javascript", "data", "blob",
                "about", "intent", "vbscript").contains(scheme.toLowerCase(Locale.ROOT))) return;
        try {
            Intent open = new Intent(Intent.ACTION_VIEW, uri);
            if ("https".equalsIgnoreCase(scheme) || "http".equalsIgnoreCase(scheme))
                open.addCategory(Intent.CATEGORY_BROWSABLE);
            startActivity(open);
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, "No app can open this link", Toast.LENGTH_SHORT).show();
        }
    }

    private void rememberPage(String url) {
        if (url == null || !sameOrigin(Uri.parse(url))) return;
        String path = url.substring(webOrigin.length());
        if (validPath(path)) getPreferences(MODE_PRIVATE).edit().putString("page", path).apply();
    }

    private String intentPath(Intent intent) {
        if (intent == null || !Intent.ACTION_VIEW.equals(intent.getAction())
                || !"parseh-job".equals(intent.getScheme())
                || !Background.tapKey(this).equals(intent.getStringExtra("tap-key"))) return null;
        String path = intent.getStringExtra("path");
        intent.removeExtra("path");
        return validPath(path) ? path : null;
    }
    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        destination = intentPath(intent);
        if (connected && destination != null) {
            web.loadUrl(endpoint.origin + destination);
            destination = null;
        }
    }

    private void resumePage() {
        if (resumed && connected && web != null && didPause) {
            didPause = false;
            web.evaluateJavascript("window.ParsehPage && ParsehPage.onResume()", null);
            deliverInsets();
        }
    }
    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        Background.foreground(true);
        if (web != null) web.onResume();
        resumePage();
    }
    @Override protected void onPause() {
        Background.foreground(false);
        resumed = false;
        didPause = true;
        if (web != null) {
            rememberPage(web.getUrl());
            web.onPause();
        }
        super.onPause();
    }
    @Override protected void onStop() {
        connected = false;
        warmLease = lease;
        lease = null;
        handler.postDelayed(endGrace, 30_000);
        super.onStop();
    }

    private void disposeWebView() {
        leaveFullscreen();
        files.clear();
        if (bridge != null) bridge.close();
        root.removeView(web);
        web.destroy();
        web = null;
        webOrigin = null;
        afterConnect.clear();
    }

    @Override protected void onDestroy() {
        handler.removeCallbacks(endGrace);
        endGrace.run();
        if (web != null) disposeWebView();
        super.onDestroy();
    }
}
