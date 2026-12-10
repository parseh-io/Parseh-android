// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Color;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Build;
import android.util.Log;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebSettingsCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * The video door's YouTube player in a WebView of its own, underneath the page.
 *
 * <p>Parseh's player page ({@code youtube/lib/appplayer.html} in the installed tree) is loaded with
 * {@code loadDataWithBaseURL("https://<application id>/", ...)}, so YouTube receives the app's ID as the Referer
 * and nothing in this WebView is on the loopback address. The door asks for it through {@code ParsehApp.player}
 * (bridge.js, AndroidBridge's {@code player} call), reports where its see-through box is and what it draws over
 * it, and drives the player with a fixed list of commands. The player page's one door to the shell is a message
 * listener for its own origin and main frame.
 */
final class PlayerHost {
    static final String TAG = "ParsehPlayer";
    static final String PAGE = "parseh/youtube/lib/appplayer.html";
    private static final Pattern VIDEO = Pattern.compile("[A-Za-z0-9_-]{11}");
    private static final Set<String> COMMANDS = new HashSet<>(Arrays.asList(
            "play", "pause", "seek", "rate", "mute", "unmute", "volume"));
    private static final int MAX_OVER = 64;

    private final MainActivity activity;
    private final ViewGroup root;
    private final WebView main;
    private final String appHost, base, origin;
    private WebView view;
    private JavaScriptReplyProxy page, door;
    private String video;
    private boolean fs, touched;
    private final ArrayList<String> early = new ArrayList<>();
    private final Rect box = new Rect();
    private final List<Rect> over = new ArrayList<>();

    PlayerHost(MainActivity activity, ViewGroup root, WebView main) {
        this.activity = activity;
        this.root = root;
        this.main = main;
        // The app's ID as Android knows it, never typed a second time.
        appHost = activity.getPackageName().toLowerCase(Locale.ROOT);
        origin = "https://" + appHost;
        base = origin + "/";
    }

    /** Whether the installed Parseh carries the player page. An older Parseh does not: its door embeds as before. */
    static boolean offered(Context context) {
        return new File(context.getNoBackupFilesDir(), PAGE).isFile();
    }

    boolean open() { return view != null; }

    /** AndroidBridge's {@code player} call, from the main page's own origin and main frame. */
    Object handle(JSONObject args, JavaScriptReplyProxy from) throws Exception {
        switch (args.getString("op")) {
            case "open": open(args.getString("video"), args.optInt("fs") == 1, from); return true;
            case "send": return send(args.getJSONObject("command"));
            case "place": place(args.getJSONObject("box"), args.optJSONArray("over"), args.getDouble("ratio")); return null;
            case "close": close(); return null;
            default: throw new IllegalArgumentException("Unknown player call");
        }
    }

    static WebResourceResponse answer(int code, String reason) {
        return new WebResourceResponse("text/plain", "UTF-8", code, reason, Collections.<String, String>emptyMap(),
                new ByteArrayInputStream(new byte[0]));
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void open(String id, boolean fullscreen, JavaScriptReplyProxy from) throws Exception {
        if (!VIDEO.matcher(id).matches()) throw new IllegalArgumentException("Not a YouTube video id");
        String html = new String(Files.readAllBytes(new File(activity.getNoBackupFilesDir(), PAGE).toPath()),
                StandardCharsets.UTF_8);
        close();
        video = id;
        fs = fullscreen;
        door = from;
        touched = false;
        view = new WebView(activity);
        WebSettings s = view.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);
        // A tap on a line in Parseh starts the video from there: the play arrives as a message, not a touch in
        // this WebView. send() passes a play on only after a real touch or key since this player opened.
        s.setMediaPlaybackRequiresUserGesture(false);
        if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING))
            WebSettingsCompat.setAlgorithmicDarkeningAllowed(s, false);
        if (Build.VERSION.SDK_INT >= 29) view.setForceDarkAllowed(false);
        view.setBackgroundColor(Color.BLACK);
        WebView mine = view;
        view.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                String host = u.getHost() == null ? "" : u.getHost().toLowerCase(Locale.ROOT);
                // .app is a real top-level domain: nothing for the app's ID may reach the network.
                if (host.equals(appHost)) {
                    if (BuildConfig.DEBUG) Log.i(TAG, "answered in the app: " + req.getMethod() + " " + u);
                    return answer(404, "Not Found");
                }
                // Nothing on this device's loopback is this player's business.
                if (host.equals("127.0.0.1") || host.equals("localhost") || host.equals("[::1]"))
                    return answer(403, "Forbidden");
                if (BuildConfig.DEBUG && host.equals("www.youtube.com") && u.getPath() != null
                        && u.getPath().startsWith("/embed/"))
                    Log.i(TAG, "embed " + u.getPath() + " referer " + req.getRequestHeaders().get("Referer"));
                return null;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                if (!req.isForMainFrame()) return false;
                // YouTube's logo, a title, an end-screen link: never in this WebView, outside as any link.
                if (BuildConfig.DEBUG) Log.i(TAG, "navigation cancelled, opened outside: " + req.getUrl());
                activity.openOutside(req.getUrl());
                return true;
            }
            // What the playback probe (diagnostics/webview) reads as a transport error: debug builds only.
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (BuildConfig.DEBUG && relevant(req)) Log.i(TAG, "transport " + req.getUrl().getHost()
                        + req.getUrl().getPath() + " " + err.getDescription());
            }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse resp) {
                if (BuildConfig.DEBUG && relevant(req)) Log.i(TAG, "transport " + req.getUrl().getHost()
                        + req.getUrl().getPath() + " HTTP " + resp.getStatusCode());
            }
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail detail) {
                Log.w(TAG, "The player's renderer is gone (crash: " + detail.didCrash() + ")");
                if (v == view) {
                    JavaScriptReplyProxy told = door;
                    close();
                    door = told;
                    tell(kind("gone"));
                    door = null;
                } else v.destroy();
                return true;
            }
        });
        view.setWebChromeClient(new WebChromeClient() {
            @Override public void onShowCustomView(View custom, CustomViewCallback cb) {
                activity.showCustomView(custom, cb);
            }
            @Override public void onHideCustomView() { activity.leaveFullscreen(); }
        });
        WebViewCompat.addWebMessageListener(view, "ParsehPlayerHost", Collections.singleton(origin),
                (v, message, source, isMain, proxy) -> {
                    if (v != view || !isMain || !origin.equals(source.toString())) return;
                    try { fromPage(new JSONObject(message.getData()), proxy); }
                    catch (Exception e) { Log.w(TAG, "player page message refused: " + e); }
                });
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(1, 1);
        view.setVisibility(View.INVISIBLE);
        // Underneath the page: the page's see-through box shows it.
        root.addView(view, Math.max(0, root.indexOfChild(main)), lp);
        main.setBackgroundColor(Color.TRANSPARENT);
        view.loadDataWithBaseURL(base, html, "text/html", "UTF-8", null);
        if (BuildConfig.DEBUG) Log.i(TAG, "opened " + id + " at " + base + " on "
                + WebView.getCurrentWebViewPackage().versionName);
    }

    private boolean relevant(WebResourceRequest req) {
        String host = req.getUrl().getHost();
        return host != null && !host.equals(appHost) && (req.isForMainFrame() || host.equals("www.youtube.com")
                || host.endsWith(".googlevideo.com"));
    }

    private static boolean finite(Object x) {
        return x instanceof Number && !Double.isNaN(((Number) x).doubleValue())
                && !Double.isInfinite(((Number) x).doubleValue());
    }

    private static JSONObject kind(String kind) {
        try { return new JSONObject().put("kind", kind); } catch (Exception e) { throw new IllegalStateException(e); }
    }

    /** What the player page says, checked field by field and passed on as data. */
    private void fromPage(JSONObject m, JavaScriptReplyProxy proxy) throws Exception {
        String k = m.getString("kind");
        switch (k) {
            case "hello":
                page = proxy;
                post(new JSONObject().put("cmd", "load").put("id", video).put("fs", fs ? 1 : 0).toString());
                for (String c : early) post(c);
                early.clear();
                return;
            case "ready": case "state": {
                JSONObject in = m.getJSONObject("snap"), snap = new JSONObject();
                for (String f : new String[]{"t", "d", "state", "rate", "volume", "ack"})
                    if (finite(in.opt(f))) snap.put(f, in.getDouble(f));
                if (in.opt("muted") instanceof Boolean) snap.put("muted", in.getBoolean("muted"));
                JSONArray rates = in.optJSONArray("rates");
                if (rates != null && rates.length() <= 16) {
                    JSONArray clean = new JSONArray();
                    for (int i = 0; i < rates.length(); i++) if (finite(rates.opt(i))) clean.put(rates.getDouble(i));
                    snap.put("rates", clean);
                }
                tell(kind(k).put("snap", snap));
                return;
            }
            case "error": tell(kind(k).put("code", m.optInt("code"))); return;
            case "failed": tell(kind(k)); return;
            default: throw new IllegalArgumentException("unknown kind");
        }
    }

    private void tell(JSONObject message) {
        if (door == null) return;
        try { door.postMessage(new JSONObject().put("player", message).toString()); }
        catch (Exception ignored) { /* The page may already have left. */ }
    }

    private void post(String command) {
        if (page == null) { early.add(command); return; }
        try { page.postMessage(command); } catch (Exception ignored) { /* The player page has gone. */ }
    }

    /** One command of the fixed list, its arguments checked, rebuilt as data. False: a play before any touch. */
    private boolean send(JSONObject in) throws Exception {
        if (view == null) return false;
        String cmd = in.getString("cmd");
        if (!COMMANDS.contains(cmd)) throw new IllegalArgumentException("Unknown player command");
        JSONObject out = new JSONObject().put("cmd", cmd);
        if (finite(in.opt("seq")) && in.getLong("seq") >= 0) out.put("seq", in.getLong("seq"));
        switch (cmd) {
            case "play":
                // The player never starts without the person: a touch or a key, in Parseh or on the picture.
                if (!touched) {
                    if (BuildConfig.DEBUG) Log.i(TAG, "play refused: no touch since the player opened");
                    return false;
                }
                break;
            case "seek": out.put("t", bounded(in, "t", 0, 1e7)); break;
            case "rate": out.put("r", bounded(in, "r", 0.0625, 16)); break;
            case "volume": out.put("v", bounded(in, "v", 0, 100)); break;
            default: break;
        }
        post(out.toString());
        return true;
    }

    private static double bounded(JSONObject in, String field, double min, double max) throws Exception {
        if (!finite(in.opt(field))) throw new IllegalArgumentException("Not a number: " + field);
        double v = in.getDouble(field);
        if (v < min || v > max) throw new IllegalArgumentException("Out of range: " + field);
        return v;
    }

    private static Rect pixels(JSONObject r, double ratio) throws Exception {
        double x = bounded(r, "x", -1e5, 1e5), y = bounded(r, "y", -1e5, 1e5);
        double w = bounded(r, "w", 0, 1e5), h = bounded(r, "h", 0, 1e5);
        return new Rect((int) Math.round(x * ratio), (int) Math.round(y * ratio),
                (int) Math.round((x + w) * ratio), (int) Math.round((y + h) * ratio));
    }

    /** The door's box and what it draws over it, in CSS px of the page's viewport. */
    private void place(JSONObject b, JSONArray o, double ratio) throws Exception {
        if (view == null) return;
        if (!(ratio > 0.1 && ratio < 10)) throw new IllegalArgumentException("Out of range: ratio");
        Rect r = pixels(b, ratio);
        if (o != null && o.length() > MAX_OVER) throw new IllegalArgumentException("Too many rectangles");
        over.clear();
        if (o != null) for (int i = 0; i < o.length(); i++) over.add(pixels(o.getJSONObject(i), ratio));
        // The main WebView starts at the window's corner, the same as the container: the page's viewport is it.
        int[] at = {main.getLeft(), main.getTop()};
        r.offset(at[0], at[1]);
        for (Rect c : over) c.offset(at[0], at[1]);
        box.set(r);
        if (BuildConfig.DEBUG) Log.i(TAG, "placed " + r.toShortString() + " under " + over.size() + " of Parseh's");
        if (r.width() < 1 || r.height() < 1) {
            view.setVisibility(View.INVISIBLE);
            box.setEmpty();
            return;
        }
        ViewGroup.LayoutParams lp = view.getLayoutParams();
        if (lp.width != r.width() || lp.height != r.height()) {
            lp.width = r.width();
            lp.height = r.height();
            view.setLayoutParams(lp);
        }
        view.setTranslationX(r.left);
        view.setTranslationY(r.top);
        view.setVisibility(View.VISIBLE);
    }

    /** At a finger's first touch: whether the whole gesture is the player's. Any touch counts as the person's. */
    boolean takes(MotionEvent ev) {
        touched = true;
        if (view == null || view.getVisibility() != View.VISIBLE) return false;
        int x = Math.round(ev.getX()), y = Math.round(ev.getY());
        if (!box.contains(x, y)) return false;
        for (Rect r : over) if (r.contains(x, y)) return false;
        return true;
    }

    void keyed() { touched = true; }

    /** The real event, moved into the player's own coordinates. */
    boolean dispatch(MotionEvent ev) {
        if (view == null) return false;
        MotionEvent copy = MotionEvent.obtain(ev);
        copy.offsetLocation(-view.getX(), -view.getY());
        boolean handled = view.dispatchTouchEvent(copy);
        copy.recycle();
        return handled;
    }

    void pause() { if (view != null) view.onPause(); }
    void resume() { if (view != null) view.onResume(); }

    /** Gone with its page: a main-frame navigation, disposeWebView, the activity's end, or the door's own close. */
    void close() {
        early.clear();
        page = null;
        box.setEmpty();
        over.clear();
        if (view == null) { door = null; return; }
        WebView old = view;
        view = null;
        door = null;
        root.removeView(old);
        old.destroy();
        main.setBackgroundColor(Color.WHITE);
        if (BuildConfig.DEBUG) Log.i(TAG, "closed");
    }
}
