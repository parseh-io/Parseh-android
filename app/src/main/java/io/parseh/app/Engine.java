// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Bundle;
import android.os.IBinder;
import android.util.AtomicFile;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import org.json.JSONObject;

public final class Engine {
    private Engine() {}
    private static final Set<Lease> leases = Collections.newSetFromMap(new IdentityHashMap<>());

    public static synchronized String deviceId(Context ctx) {
        AtomicFile file = new AtomicFile(new File(ctx.getNoBackupFilesDir(), "device-id"));
        try {
            return UUID.fromString(new String(file.readFully(), StandardCharsets.US_ASCII)).toString();
        } catch (FileNotFoundException firstStart) {
            var legacy = ctx.getSharedPreferences("install", Context.MODE_PRIVATE);
            String id = legacy.getString("device", UUID.randomUUID().toString());
            FileOutputStream out = null;
            try {
                out = file.startWrite();
                out.write(id.getBytes(StandardCharsets.US_ASCII));
                file.finishWrite(out);
                return id;
            } catch (IOException error) {
                if (out != null) file.failWrite(out);
                throw new IllegalStateException("Cannot save this device’s identity", error);
            }
        } catch (IOException | IllegalArgumentException error) {
            throw new IllegalStateException("Cannot read this device’s identity", error);
        }
    }

    public static File inbox(Context ctx) {
        File folder = new File(ctx.getNoBackupFilesDir(), "inbox");
        if (!folder.isDirectory() && !folder.mkdirs() && !folder.isDirectory())
            throw new IllegalStateException("Cannot create the Review later inbox");
        return folder;
    }

    public static synchronized Endpoint current() {
        for (Lease lease : leases) if (lease.endpoint != null) return lease.endpoint;
        return null;
    }

    /** A response other than 2xx, so callers can tell a door that a pinned release lacks. */
    public static final class Status extends IOException {
        public final int code;
        Status(int code) {
            super("Parseh answered HTTP " + code);
            this.code = code;
        }
    }

    public static final class Endpoint {
        public final String origin;
        public final String key;

        Endpoint(Bundle values) {
            origin = values.getString("origin");
            key = values.getString("key");
        }

        public JSONObject request(String path, JSONObject body) throws Exception {
            return request(path, body, 30_000);
        }

        JSONObject request(String path, JSONObject body, int timeout) throws Exception {
            URI base = URI.create(origin);
            URI url = base.resolve(path);
            if (!path.startsWith("/") || !base.getScheme().equals(url.getScheme()) ||
                    !base.getRawAuthority().equals(url.getRawAuthority()))
                throw new IllegalArgumentException("Expected a path on this Parseh");
            HttpURLConnection http = (HttpURLConnection)url.toURL().openConnection(Proxy.NO_PROXY);
            try {
                http.setConnectTimeout(Math.min(5000, timeout));
                http.setReadTimeout(timeout);
                http.setInstanceFollowRedirects(false);
                http.setRequestProperty("Cookie", "parseh_app_key=" + key);
                if (body != null) {
                    http.setRequestMethod("POST");
                    http.setDoOutput(true);
                    http.setRequestProperty("Content-Type", "application/json");
                    try (OutputStream out = http.getOutputStream()) {
                        out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                    }
                }
                if (http.getResponseCode() / 100 != 2) throw new Status(http.getResponseCode());
                try (InputStream in = http.getInputStream()) {
                    return new JSONObject(text(in));
                }
            } finally { http.disconnect(); }
        }

        /** POST raw bytes. Answers {"status": code, "body": the answer's text} whatever the status. */
        JSONObject post(String path, String type, byte[] body, int timeout) throws Exception {
            URI base = URI.create(origin);
            URI url = base.resolve(path);
            if (!path.startsWith("/") || !base.getRawAuthority().equals(url.getRawAuthority()))
                throw new IllegalArgumentException("Expected a path on this Parseh");
            HttpURLConnection http = (HttpURLConnection)url.toURL().openConnection(Proxy.NO_PROXY);
            try {
                http.setConnectTimeout(Math.min(5000, timeout));
                http.setReadTimeout(timeout);
                http.setInstanceFollowRedirects(false);
                http.setRequestProperty("Cookie", "parseh_app_key=" + key);
                http.setRequestMethod("POST");
                http.setDoOutput(true);
                http.setFixedLengthStreamingMode(body.length);
                http.setRequestProperty("Content-Type", type);
                try (OutputStream out = http.getOutputStream()) { out.write(body); }
                int code = http.getResponseCode();
                InputStream in = code / 100 == 2 ? http.getInputStream() : http.getErrorStream();
                String answer = "";
                if (in != null) try (InputStream stream = in) { answer = text(stream); }
                return new JSONObject().put("status", code).put("body", answer);
            } finally { http.disconnect(); }
        }

        private static String text(InputStream in) throws IOException {
            try (ByteArrayOutputStream buffer = new ByteArrayOutputStream()) {
                byte[] bytes = new byte[8192];
                int count;
                while ((count = in.read(bytes)) != -1) buffer.write(bytes, 0, count);
                return buffer.toString("UTF-8");
            }
        }
    }

    public static Lease connect(Context ctx) { return new Lease(ctx.getApplicationContext()); }

    public static final class Lease implements AutoCloseable, ServiceConnection {
        public final CompletableFuture<Endpoint> ready = new CompletableFuture<>();
        public final CompletableFuture<Boolean> cold = new CompletableFuture<>();
        public final CompletableFuture<Void> disconnected = new CompletableFuture<>();
        private final Context context;
        private final long workerId = android.os.SystemClock.elapsedRealtimeNanos();
        private boolean bound;
        private boolean closed;
        private volatile IEngine service;
        private Boolean uiVisible;
        private Endpoint endpoint;

        private Lease(Context ctx) {
            context = ctx;
            Intent launch = new Intent(ctx, EngineService.class).putExtra("identity", deviceId(ctx))
                    .putExtra("notificationKey", Background.tapKey(ctx));
            synchronized (Engine.class) {
                bound = ctx.bindService(launch, this, Context.BIND_AUTO_CREATE);
                if (bound) leases.add(this);
                else ready.completeExceptionally(new IOException("Cannot start Parseh"));
            }
        }

        @Override public void onServiceConnected(ComponentName name, IBinder binder) {
            IEngine engine = IEngine.Stub.asInterface(binder);
            synchronized (Engine.class) {
                if (closed) return;
                service = engine;
                if (uiVisible != null) setUiVisible(uiVisible);
            }
            CompletableFuture.runAsync(() -> {
                try {
                    cold.complete(!engine.isReady());
                    Bundle result = engine.ready();
                    if (result.containsKey("error")) throw new IOException(result.getString("error"));
                    Endpoint e = new Endpoint(result);
                    synchronized (Engine.class) {
                        if (closed || service != engine) return;
                        endpoint = e;
                    }
                    ready.complete(e);
                } catch (Exception e) { cold.completeExceptionally(e); ready.completeExceptionally(e); }
            });
        }

        @Override public void onServiceDisconnected(ComponentName name) {
            synchronized (Engine.class) {
                if (closed) return;
                endpoint = null;
                service = null;
            }
            disconnected.complete(null);
            ready.completeExceptionally(new IOException("Android stopped Parseh"));
        }
        @Override public void onBindingDied(ComponentName name) { onServiceDisconnected(name); }

        public void setUiVisible(boolean visible) {
            synchronized (Engine.class) {
                if (closed) return;
                uiVisible = visible;
                try { if (service != null) service.setUiVisible(visible); }
                catch (android.os.RemoteException gone) { /* disconnected callback follows */ }
            }
        }

        public void finishBackgroundSession(boolean allowContinuation) {
            IEngine engine = service;
            try { if (engine != null) engine.finishBackgroundSession(workerId, allowContinuation); }
            catch (android.os.RemoteException gone) { /* no background hold survives */ }
        }

        /** The visible page's work record with its display line, or null when the page reports idle. */
        public void pageWork(String record) {
            IEngine engine = service;
            try { if (engine != null) engine.pageWork(record); }
            catch (android.os.RemoteException gone) { /* the engine's own observer still reads /__work */ }
        }

        public CompletableFuture<Void> sync() { return sync(null); }
        public CompletableFuture<Void> syncInBackground() { return sync(Background.choice(context)); }

        private CompletableFuture<Void> sync(String backgroundChoice) {
            return ready.thenRunAsync(() -> {
                IEngine engine = service;
                if (engine == null) throw new IllegalStateException("Android stopped Parseh");
                try { engine.syncNow(backgroundChoice, backgroundChoice == null ? 0 : workerId); }
                catch (Exception e) { throw new CompletionException(e); }
            });
        }

        @Override public void close() {
            synchronized (Engine.class) {
                if (closed) return;
                closed = true;
                endpoint = null;
                service = null;
                leases.remove(this);
                if (bound) context.unbindService(this);
            }
            ready.cancel(false);
        }
    }
}
