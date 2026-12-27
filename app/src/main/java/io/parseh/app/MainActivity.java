// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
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
    private static final int SEPIA = 0xffece5d4;
    private FrameLayout root;
    private LinearLayout splash;
    private TextView status;
    private ProgressBar progress;
    private WebView web;
    private AndroidBridge bridge;
    private PlayerHost player;
    private FileDoors files;
    private Engine.Lease lease;
    private final android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable endGrace = this::releaseLease;
    Engine.Endpoint endpoint;
    private String webOrigin, destination;
    private boolean started, connected, resumed, didPause, backInFlight;
    private int connectionAttempt;
    private final ArrayList<Runnable> afterConnect = new ArrayList<>();
    private View fullscreen;
    private WebChromeClient.CustomViewCallback fullCallback;
    private PermissionRequest micRequest;
    private Insets bars = Insets.NONE;
    private int keyboard;
    private int densityDpi;
    private Runnable cameraGranted, cameraDenied;
    private final ActivityResultLauncher<String> askMic = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> answerMic(ok));
    private final ActivityResultLauncher<String> askCamera = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> {
                Runnable action = ok ? cameraGranted : cameraDenied;
                cameraGranted = cameraDenied = null;
                if (action != null) action.run();
            });
    private java.util.function.Consumer<Boolean> notifyAnswer;
    private final ActivityResultLauncher<String> askNotify = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> {
                java.util.function.Consumer<Boolean> answer = notifyAnswer;
                notifyAnswer = null;
                if (answer != null) answer.accept(ok);
            });
    // The site view's answer goes to the page that asked (AndroidBridge "site"); one view at a time.
    private java.util.function.Consumer<Object> siteAnswer;
    private String siteSource, siteWord;
    private final ActivityResultLauncher<Intent> askSite = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(), result -> {
                java.util.function.Consumer<Object> answer = siteAnswer;
                siteAnswer = null;
                if (answer == null) return;
                String said = result.getData() == null ? null
                        : result.getData().getStringExtra(SiteActivity.EXTRA_ANSWER);
                Object value;
                try { value = said == null ? SitePolicy.closed(siteSource, siteWord) : new org.json.JSONObject(said); }
                catch (org.json.JSONException e) { value = SitePolicy.closed(siteSource, siteWord); }
                answer.accept(value);
            });
    private long rendererGoneAt;
    private String rendererGonePage;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        Timing.processStarted("activity");
        Timing.mark("activity-create");
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 29) {
            getWindow().setStatusBarContrastEnforced(false);
            getWindow().setNavigationBarContrastEnforced(false);
        }
        densityDpi = getResources().getConfiguration().densityDpi;
        files = new FileDoors(this, state);
        root = new Route(this);
        splash = new LinearLayout(this);
        splash.setOrientation(LinearLayout.VERTICAL);
        splash.setGravity(Gravity.CENTER);
        splash.setClickable(true);
        progress = new ProgressBar(this);
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setPadding(32, 24, 32, 24);
        splash.addView(progress);
        splash.addView(status);
        splash.setVisibility(View.GONE);
        root.addView(splash);
        setContentView(root);
        // A fresh install opens in Parseh's sepia palette. Later starts match the page last shown.
        paint(getPreferences(MODE_PRIVATE).getInt("pageColor", SEPIA));
        destination = state == null ? intentPath(getIntent()) : null;
        Background.schedule(this);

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

    // The person changes the display size, or the window moves to a screen of another density, with Parseh open. The
    // WebView keeps its width in the old density's CSS pixels until its size in pixels changes, so the page was cut
    // off or left part of the screen empty: one pixel off and on again makes it measure.
    @Override public void onConfigurationChanged(android.content.res.Configuration now) {
        super.onConfigurationChanged(now);
        if (now.densityDpi == densityDpi) return;
        densityDpi = now.densityDpi;
        WebView current = web;
        if (current == null) return;
        current.post(() -> {
            rightMargin(current, 1);
            current.postDelayed(() -> rightMargin(current, 0), 50);
        });
        deliverInsets();
    }

    private static void rightMargin(WebView view, int pixels) {
        if (!(view.getLayoutParams() instanceof FrameLayout.LayoutParams)) return;
        FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) view.getLayoutParams();
        lp.rightMargin = pixels;
        view.setLayoutParams(lp);
    }

    @Override protected void onStart() {
        super.onStart();
        started = true;
        handler.removeCallbacks(endGrace);
        connect();
    }

    private void releaseLease() {
        connectionAttempt++;
        if (lease == null) return;
        Engine.Lease previous = lease;
        lease = null;
        previous.close();
    }

    private void connect() {
        if (!started) return;
        if (lease == null) {
            Engine.Lease binding = Engine.connect(this);
            lease = binding;
            binding.disconnected.thenRun(() -> runOnUiThread(() -> {
                if (lease != binding) return;
                connected = false;
                releaseLease();
                if (started && !isFinishing() && !isDestroyed()) connect();
            }));
        }
        Engine.Lease starting = lease;
        int attempt = ++connectionAttempt;
        starting.setUiVisible(true);
        starting.cold.thenAccept(cold -> runOnUiThread(() -> {
            if (cold && attempt == connectionAttempt && !starting.ready.isDone()) {
                progress.setVisibility(View.VISIBLE);
                status.setText("Starting…");
                status.setOnClickListener(null);
                splash.setVisibility(View.VISIBLE);
                if (BuildConfig.DEBUG) android.util.Log.i("ParsehActivity", "Showing startup splash");
            }
        }));
        starting.ready.whenComplete((server, error) -> runOnUiThread(() -> {
            if (attempt != connectionAttempt) return;
            Timing.mark("endpoint-in-activity");
            if (error != null) { failed(error); return; }
            try {
                // A cold engine can reclaim its old port. Refresh its cookie without
                // discarding the draft, history or file-picker callback in a live document.
                boolean sameView = web != null && server.origin.equals(webOrigin);
                if (sameView && endpoint != null && server.key.equals(endpoint.key)) {
                    showPage(starting, false);
                    return;
                }
                if (!sameView) createWebView(server.origin);
                CookieManager.getInstance().setCookie(server.origin, "parseh_app_key=" + server.key
                        + "; Path=/; HttpOnly; SameSite=Strict", ok -> {
                    if (attempt != connectionAttempt) return;
                    if (!ok) { failed(new IllegalStateException("WebView refused the launch cookie")); return; }
                    endpoint = server;
                    showPage(starting, !sameView || web.getUrl() == null);
                });
            } catch (Exception e) { failed(e); }
        }));
    }

    private void showPage(Engine.Lease binding, boolean load) {
        connected = true;
        splash.setVisibility(View.GONE);
        if (load || destination != null) {
            String path = destination != null ? destination : getPreferences(MODE_PRIVATE).getString("page", "/");
            destination = null;
            didPause = false;
            Timing.mark("page-load");
            web.loadUrl(endpoint.origin + (validPath(path) ? path : "/"));
        } else resumePage();
        for (Runnable action : new ArrayList<>(afterConnect)) action.run();
        afterConnect.clear();
        binding.sync();
    }

    private void failed(Throwable cause) {
        releaseLease();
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
                if (player != null) player.close();
                if (bridge != null) bridge.nextDocument();
            }
            @Override public void onPageFinished(WebView view, String url) {
                Timing.mark("page-finished");
                deliverInsets();
            }
            @Override public void onPageCommitVisible(WebView view, String url) { Timing.mark("page-visible"); }
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Android killed or lost the page's renderer. Never let it take the app down: rebuild the
                // WebView and open the same page, whose own draft restores what was on it.
                android.util.Log.w("Parseh", "The page's renderer is gone (crash: " + detail.didCrash() + ")");
                if (view == web) rebuildPage();
                else view.destroy();
                return true;
            }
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
            @Override public void onShowCustomView(View view, CustomViewCallback cb) { showCustomView(view, cb); }
            @Override public void onHideCustomView() { leaveFullscreen(); }
        });
        bridge = new AndroidBridge(this, web, origin);
        player = new PlayerHost(this, root, web);
        web.setDownloadListener((url, agent, disposition, mime, length) -> {
            Uri u = Uri.parse(url);
            if (sameOrigin(u)) bridge.download(url, disposition, mime);
            else openOutside(u);
        });
        root.addView(web, 0, new FrameLayout.LayoutParams(-1, -1));
        ViewCompat.requestApplyInsets(root);
    }

    private void rebuildPage() {
        String origin = webOrigin;
        String page = getPreferences(MODE_PRIVATE).getString("page", "/");
        long now = android.os.SystemClock.elapsedRealtime();
        // A page that takes its renderer down again at once opens the home page instead of looping.
        if (page.equals(rendererGonePage) && now - rendererGoneAt < 30_000) page = "/";
        rendererGonePage = page;
        rendererGoneAt = now;
        disposeWebView();
        try {
            createWebView(origin);
        } catch (Exception e) { failed(e); return; }
        destination = page;
        if (connected && endpoint != null) {
            destination = null;
            didPause = !resumed;
            web.loadUrl(endpoint.origin + (validPath(page) ? page : "/"));
        }
    }

    /** A video's own full screen, the page's or the player's (PlayerHost): over everything, the bars hidden. */
    void showCustomView(View view, WebChromeClient.CustomViewCallback cb) {
        if (fullscreen != null) { cb.onCustomViewHidden(); return; }
        fullscreen = view;
        fullCallback = cb;
        root.addView(view);
        web.setVisibility(View.INVISIBLE);
        WindowInsetsControllerCompat ctl = WindowCompat.getInsetsController(getWindow(), root);
        ctl.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        ctl.hide(WindowInsetsCompat.Type.systemBars());
    }

    PlayerHost player() {
        if (player == null) throw new IllegalStateException("No page is open");
        return player;
    }

    /**
     * Around the page and the player underneath it: when a finger goes down, the whole gesture goes to the player
     * if the point is in the door's box and nothing of Parseh's lies over it there, otherwise to the page.
     */
    private final class Route extends FrameLayout {
        private boolean toPlayer;

        Route(Context context) { super(context); }

        @Override public boolean dispatchTouchEvent(MotionEvent ev) {
            if (ev.getActionMasked() == MotionEvent.ACTION_DOWN) {
                boolean takes = player != null && player.takes(ev);
                toPlayer = takes && fullscreen == null && splash.getVisibility() != View.VISIBLE;
            }
            if (!toPlayer) return super.dispatchTouchEvent(ev);
            int action = ev.getActionMasked();
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) toPlayer = false;
            return player != null && player.dispatch(ev);
        }
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        if (player != null && event.getAction() == KeyEvent.ACTION_DOWN) player.keyed();
        return super.dispatchKeyEvent(event);
    }

    void leaveFullscreen() {
        if (fullscreen == null) return;
        root.removeView(fullscreen);
        fullscreen = null;
        web.setVisibility(View.VISIBLE);
        WindowCompat.getInsetsController(getWindow(), root).show(WindowInsetsCompat.Type.systemBars());
        WebChromeClient.CustomViewCallback cb = fullCallback;
        fullCallback = null;
        cb.onCustomViewHidden();
    }

    /** The page's own back first; else the page above it. Never the browser's previous page, and never a wait. */
    private void back() {
        Timing.mark("back");
        if (web == null || !connected) { finish(); return; }
        if (fullscreen != null) { leaveFullscreen(); return; }
        WebView current = web;
        // A second press while the page has not answered goes up at once.
        if (backInFlight) { backInFlight = false; handler.removeCallbacks(backDeadline); up(current); return; }
        backInFlight = true;
        backDeadline = () -> { if (backInFlight && current == web) { backInFlight = false; up(current); } };
        handler.postDelayed(backDeadline, BACK_ANSWER_MS);
        current.evaluateJavascript("!!(window.ParsehPage && ParsehPage.onBack())", took -> {
            if (!backInFlight || current != web) return;
            backInFlight = false;
            handler.removeCallbacks(backDeadline);
            if (!"true".equals(took)) up(current);
        });
    }

    // A busy page answers ParsehPage.onBack() late; the person's back does not wait for it.
    static final int BACK_ANSWER_MS = 400;
    private Runnable backDeadline = () -> {};
    private void up(WebView current) {
        String url = current.getUrl();
        String parent = Navigation.parentOf(url == null ? null : Uri.parse(url).getPath());
        if (parent == null) moveTaskToBack(true);
        else current.loadUrl(endpoint.origin + parent);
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

    private boolean notificationsAllowed() {
        return Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
    }

    // One flag for every reason a page gives, so the person is asked once.
    boolean needsJobPermission() {
        return !notificationsAllowed() && !getPreferences(MODE_PRIVATE).getBoolean("askedJobs", false);
    }

    /** parseh:wants-notifications: say the page's sentence, then let Android ask. Answers whether they are allowed. */
    void wantsNotifications(String why, java.util.function.Consumer<Boolean> answer) {
        if (notificationsAllowed()) { answer.accept(true); return; }
        if (!needsJobPermission() || !resumed || notifyAnswer != null) { answer.accept(false); return; }
        getPreferences(MODE_PRIVATE).edit().putBoolean("askedJobs", true).apply();
        String sentence = why == null || why.trim().isEmpty()
                ? "Parseh shows its progress in a notification while it works in the background." : why.trim();
        new android.app.AlertDialog.Builder(this)
                .setTitle("Allow notifications?")
                .setMessage(sentence)
                .setPositiveButton("Continue", (d, w) -> {
                    notifyAnswer = answer;
                    askNotify.launch(Manifest.permission.POST_NOTIFICATIONS);
                })
                .setNegativeButton("Not now", (d, w) -> answer.accept(false))
                .setOnCancelListener(d -> answer.accept(false))
                .show();
    }

    boolean jobSent() {
        if (!needsJobPermission()) return true;
        if (!resumed) return false;
        askNotify.launch(Manifest.permission.POST_NOTIFICATIONS);
        getPreferences(MODE_PRIVATE).edit().putBoolean("askedJobs", true).apply();
        return true;
    }

    void pageWork(String record) {
        if (lease != null) lease.pageWork(record);
    }

    FileDoors files() { return files; }

    /** Opens the site view on SOURCE's page of WORD; false while one is open. A source or word SitePolicy refuses throws. */
    boolean lookUpSite(String source, String word, java.util.function.Consumer<Object> answer) {
        if (Build.VERSION.SDK_INT < 28) throw new IllegalStateException("Not on this Android version");
        SitePolicy policy = new SitePolicy(source, word);
        if (siteAnswer != null) return false;
        siteAnswer = answer;
        siteSource = policy.key;
        siteWord = policy.word;
        askSite.launch(new Intent(this, SiteActivity.class)
                .putExtra(SiteActivity.EXTRA_SOURCE, policy.key).putExtra(SiteActivity.EXTRA_WORD, policy.word)
                .putExtra(SiteActivity.EXTRA_COLOR, getPreferences(MODE_PRIVATE).getInt("pageColor", SEPIA)));
        return true;
    }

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
            paint(rgb);
            getPreferences(MODE_PRIVATE).edit().putInt("pageColor", rgb).apply();
        } catch (IllegalArgumentException ignored) {}
    }

    private void paint(int rgb) {
        boolean light = Color.luminance(rgb) >= 0.18;
        WindowInsetsControllerCompat ctl = WindowCompat.getInsetsController(getWindow(), root);
        ctl.setAppearanceLightStatusBars(light);
        ctl.setAppearanceLightNavigationBars(light);
        root.setBackgroundColor(rgb);
        splash.setBackgroundColor(rgb);
        status.setTextColor(light ? Color.BLACK : Color.WHITE);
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

    void openOutside(Uri uri) {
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
        if (intent != null && EngineService.SHOW_COMPUTERS.equals(intent.getAction())) return "/m/settings/devices/";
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
    /** While Parseh is on screen, ask the engine to stay alive in a quiet foreground service until the task leaves recents. */
    private void keepAlive() {
        try {
            startForegroundService(new Intent(this, EngineService.class).setAction(EngineService.KEEP));
        } catch (IllegalStateException | SecurityException refused) {
            // The binding of this activity still holds the engine while it is open.
            android.util.Log.w("Parseh", "Android did not let Parseh stay ready in recent apps", refused);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        keepAlive();
        if (lease != null) lease.setUiVisible(true);
        Background.foreground(true);
        if (web != null) web.onResume();
        if (player != null) player.resume();
        resumePage();
    }
    @Override protected void onPause() {
        if (lease != null) lease.setUiVisible(false);
        Background.foreground(false);
        resumed = false;
        didPause = true;
        if (web != null) {
            rememberPage(web.getUrl());
            web.onPause();
        }
        if (player != null) player.pause();
        super.onPause();
    }
    @Override protected void onStop() {
        started = false;
        connectionAttempt++;
        connected = false;
        handler.postDelayed(endGrace, EngineService.IDLE_GRACE_MS);
        super.onStop();
    }

    private void disposeWebView() {
        leaveFullscreen();
        files.clear();
        if (player != null) player.close();
        player = null;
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
