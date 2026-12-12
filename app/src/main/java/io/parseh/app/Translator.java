// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Build;
import android.os.IBinder;

import io.parseh.app.mt.Marian;
import io.parseh.app.mt.Spec;
import io.parseh.app.mt.TranslatorException;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.function.IntSupplier;

/**
 * The page's side of the app's translator ({@code ParsehApp.translator}, Parseh's docs/app.md): about, load,
 * translate and unload, each answered later, one call at a time, on a thread of its own. The work is done in
 * TranslatorService's process (":translator"); this side checks what the page sends, cuts a long list of sentences
 * into parts a binder call can carry, and gives up the parts of a page that has gone.
 */
final class Translator {
    interface Answer {
        void done(Object value);
        void failed(TranslatorException e);
    }

    // A binder call carries at most 1 MB, for everything in flight: a part is at most this many sentences and chars.
    private static final int PART_TEXTS = 32, PART_CHARS = 48_000;
    private static final long CONNECT_MS = 30_000;

    private final Context context;
    private final ExecutorService calls = Executors.newSingleThreadExecutor();
    private ServiceConnection connection;
    private CompletableFuture<ITranslator> bound;
    private int pid;
    private volatile boolean closed;

    Translator(Context context) { this.context = context.getApplicationContext(); }

    /** What the app can run: answered at once, without starting the translator's process. */
    static JSONObject about() throws Exception {
        return new JSONObject().put("engine", Marian.ENGINE).put("version", BuildConfig.ONNX_RUNTIME)
                .put("kinds", new JSONArray().put("marian"));
    }

    /** {@code page} says whether the page that asked is still the one open: a part is not started for a page gone. */
    void handle(JSONObject args, IntSupplier page, int asked, Answer answer) {
        String op = args.optString("op");
        try {
            switch (op) {
                case "about": answer.done(about()); return;
                case "load": case "translate": case "unload": break;
                default: throw new TranslatorException("runtime", "The translator has no call named " + op + ".");
            }
            String model = op.equals("unload") ? "" : args.getString("model");
            String spec = "";
            if (!op.equals("unload")) {
                JSONObject s = args.optJSONObject("spec");
                if (s == null) throw new TranslatorException("runtime", "The translator was given no spec for " + model + ".");
                Spec.of(s); // refused here, at once, as the page's stand-in refuses it
                spec = s.toString();
            }
            JSONArray texts = op.equals("translate") ? args.optJSONArray("texts") : new JSONArray();
            if (texts == null) throw new TranslatorException("runtime", "The translator's texts are a list of strings.");
            String specJson = spec;
            calls.execute(() -> {
                try {
                    if (page.getAsInt() != asked) return;
                    if (op.equals("translate")) answer.done(translate(model, specJson, texts, page, asked));
                    else if (op.equals("unload")) { if (bound != null) call("unload", "", "", "[]"); release(); answer.done(null); }
                    else answer.done(call("load", model, specJson, "[]"));
                } catch (TranslatorException e) { answer.failed(e); }
                catch (Exception e) { answer.failed(new TranslatorException("runtime", "The translator stopped: " + e, e)); }
            });
        } catch (TranslatorException e) {
            answer.failed(e);
        } catch (Exception e) {
            answer.failed(new TranslatorException("runtime", "The translator could not read the call: " + e.getMessage(), e));
        }
    }

    private JSONArray translate(String model, String spec, JSONArray texts, IntSupplier page, int asked) throws Exception {
        JSONArray out = new JSONArray();
        int i = 0;
        while (i < texts.length()) {
            if (page.getAsInt() != asked) throw new TranslatorException("runtime", "The page that asked has gone.");
            JSONArray part = new JSONArray();
            int chars = 0;
            while (i < texts.length() && part.length() < PART_TEXTS) {
                String text = texts.isNull(i) ? "" : String.valueOf(texts.get(i));
                if (part.length() > 0 && chars + text.length() > PART_CHARS) break;
                part.put(text);
                chars += text.length();
                i++;
            }
            JSONArray got = (JSONArray) call("translate", model, spec, part.toString());
            for (int k = 0; k < got.length(); k++) out.put(got.getString(k));
        }
        return out;
    }

    private Object call(String op, String model, String spec, String texts) throws Exception {
        try {
            return callOnce(op, model, spec, texts);
        } catch (android.os.DeadObjectException gone) {
            // The process had ended before this call reached it (Android took it back while it sat idle, and
            // starts it again for the binding): once more, on the process Android started anew.
            return callOnce(op, model, spec, texts);
        }
    }

    private Object callOnce(String op, String model, String spec, String texts) throws Exception {
        ITranslator service;
        try {
            service = connect().get(CONNECT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            drop();
            throw new TranslatorException("runtime", "Android did not start the translator.", e);
        }
        String reply;
        try {
            reply = service.call(op, model, spec, texts);
        } catch (android.os.DeadObjectException e) {
            drop();
            if (lowMemory()) throw new TranslatorException("memory",
                    "Android stopped the translator: this device needed its memory.", e);
            throw e;
        } catch (Exception e) {
            // Its process ended under the call: Android says why, and memory is the likeliest.
            drop();
            if (lowMemory()) throw new TranslatorException("memory",
                    "Android stopped the translator: this device needed its memory.", e);
            throw new TranslatorException("runtime", "The translator's process stopped.", e);
        }
        JSONObject answer = new JSONObject(reply);
        if (answer.has("error")) throw new TranslatorException(answer.optString("code", "runtime"), answer.getString("error"));
        return answer.opt("value");
    }

    private boolean lowMemory() {
        if (Build.VERSION.SDK_INT < 30 || pid == 0) return false;
        List<ApplicationExitInfo> exits = context.getSystemService(ActivityManager.class)
                .getHistoricalProcessExitReasons(null, pid, 1);
        return !exits.isEmpty() && exits.get(0).getReason() == ApplicationExitInfo.REASON_LOW_MEMORY;
    }

    private synchronized CompletableFuture<ITranslator> connect() {
        if (bound != null && !bound.isCompletedExceptionally()) return bound;
        CompletableFuture<ITranslator> future = new CompletableFuture<>();
        ServiceConnection link = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder service) {
                ITranslator t = ITranslator.Stub.asInterface(service);
                try { pid = t.pid(); } catch (Exception ignored) { /* asked again on the next call */ }
                future.complete(t);
            }
            @Override public void onServiceDisconnected(ComponentName name) { forget(this); }
            @Override public void onBindingDied(ComponentName name) { forget(this); }
        };
        if (closed || !context.bindService(new Intent(context, TranslatorService.class), link, Context.BIND_AUTO_CREATE)) {
            future.completeExceptionally(new IllegalStateException("Android did not start the translator"));
            return future;
        }
        connection = link;
        bound = future;
        return future;
    }

    private synchronized void forget(ServiceConnection link) {
        if (connection != link) return;
        try { context.unbindService(link); } catch (IllegalArgumentException gone) { /* already unbound */ }
        connection = null;
        bound = null;
    }

    private synchronized void drop() { if (connection != null) forget(connection); }

    /** Lets the translator's process go: its model goes with the binding (TranslatorService.onUnbind). */
    synchronized void release() { drop(); }

    void close() {
        closed = true;
        calls.execute(this::release);
        calls.shutdown();
    }
}
