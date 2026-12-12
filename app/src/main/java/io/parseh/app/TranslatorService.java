// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app;

import android.app.ActivityManager;
import android.app.Service;
import android.content.ComponentCallbacks2;
import android.content.Intent;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Process;
import android.os.SystemClock;
import android.util.Log;

import io.parseh.app.mt.Marian;
import io.parseh.app.mt.Spec;
import io.parseh.app.mt.TranslatorException;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Locale;

/**
 * Runs in ":translator": the app's translator (Parseh's docs/app.md, "The app's translator"), ONNX Runtime and one
 * OPUS-MT model, in a process of its own so that its memory (some 700 MB while it works) is never the page's or the
 * engine's, and Android can take it back without closing the page.
 *
 * <p>One model in memory at a time, loaded on first use, let go on {@code unload}, when Android asks for memory, when
 * the page lets the process go (Translator unbinds), and after {@link #IDLE_MS} unused. One call at a time: a second
 * waits for the first. Never on the main thread: binder calls arrive on binder threads.
 */
public final class TranslatorService extends Service {
    static final String TAG = "ParsehTranslator";
    static final long IDLE_MS = 10 * 60_000;
    /**
     * What a model takes while it works, for its two .onnx files' size: its peak was 1.77–1.85 × on the emulator
     * (Android 16, x86-64: 540–563 MB for 305 MB) and up to 1.97 × on a computer (Parseh-translator-models' checks).
     */
    static final double MEMORY_FACTOR = 2.0;

    private final Object one = new Object();
    private final Handler main = new Handler(Looper.getMainLooper());
    // Off the main thread: a sentence being translated holds the lock.
    private final Runnable idle = () -> new Thread(() -> unload("idle " + IDLE_MS / 60_000 + " min")).start();
    private Marian model;
    private volatile boolean busy, trimmed;

    private final ITranslator.Stub binder = new ITranslator.Stub() {
        @Override public String call(String op, String model, String specJson, String textsJson) {
            synchronized (one) {
                busy = true;
                main.removeCallbacks(idle);
                try {
                    return new JSONObject().put("value", run(op, model, specJson, textsJson)).toString();
                } catch (TranslatorException e) {
                    Log.w(TAG, op + " refused (" + e.code + "): " + e.getMessage(), e.getCause());
                    return answer(e.code, e.getMessage());
                } catch (Throwable e) {
                    Log.w(TAG, op + " failed", e);
                    return answer(e instanceof OutOfMemoryError ? "memory" : "runtime",
                            e instanceof OutOfMemoryError ? "There is not enough free memory on this device to translate."
                                    : "The translator stopped: " + e);
                } finally {
                    busy = false;
                    if (trimmed) unload("Android asked for memory");
                    trimmed = false;
                    if (TranslatorService.this.model != null) main.postDelayed(idle, IDLE_MS);
                }
            }
        }
        @Override public int pid() { return Process.myPid(); }
    };

    private static String answer(String code, String message) {
        try {
            return new JSONObject().put("error", message).put("code", code).toString();
        } catch (Exception impossible) {
            return "{\"error\": \"The translator stopped.\", \"code\": \"runtime\"}";
        }
    }

    private Object run(String op, String modelPath, String specJson, String textsJson) throws Exception {
        switch (op) {
            case "unload":
                unload("asked");
                return JSONObject.NULL;
            case "load": {
                Spec spec = Spec.of(new JSONObject(specJson));
                ensure(folder(modelPath), spec);
                return true;
            }
            case "translate": {
                Spec spec = Spec.of(new JSONObject(specJson));
                JSONArray texts = new JSONArray(textsJson);
                File folder = folder(modelPath);
                JSONArray out = new JSONArray();
                boolean any = false;
                for (int i = 0; i < texts.length(); i++) any |= !texts.optString(i, "").trim().isEmpty();
                if (any) ensure(folder, spec);
                for (int i = 0; i < texts.length(); i++) {
                    String text = texts.isNull(i) ? "" : texts.optString(i, "");
                    if (text.isEmpty()) { out.put(""); continue; }
                    long t0 = SystemClock.elapsedRealtimeNanos();
                    Marian.Output result = model.translate(text, spec);
                    if (BuildConfig.DEBUG)
                        Log.i(TAG, String.format(Locale.ROOT, "sentence %s %d chars -> %d ids in %.0f ms, rss %d MB, peak %d MB",
                                spec.direction, text.length(), result.ids.length,
                                (SystemClock.elapsedRealtimeNanos() - t0) / 1e6, rss() >> 20, peak() >> 20));
                    out.put(result.text);
                }
                return out;
            }
            default:
                throw new TranslatorException("runtime", "The translator has no call named " + op + ".");
        }
    }

    // The model's folder, relative to Parseh's home on the device: under mt/, never outside it.
    private File folder(String model) throws Exception {
        if (model == null || !model.matches("mt(/[A-Za-z0-9_][A-Za-z0-9._-]*)+"))
            throw new TranslatorException("runtime", "The translator was given a model that is not a folder of Parseh's mt/.");
        File home = new File(getNoBackupFilesDir(), "parseh");
        File folder = new File(home, model);
        if (!folder.getCanonicalPath().startsWith(new File(home, "mt").getCanonicalPath() + File.separator))
            throw new TranslatorException("runtime", "The translator was given a model outside Parseh's mt/.");
        if (!folder.isDirectory())
            throw new TranslatorException("files", "The translator's files are not on this device (" + model + ").");
        return folder;
    }

    private void ensure(File folder, Spec spec) throws TranslatorException {
        String key = Marian.key(folder, spec);
        if (model != null && model.key.equals(key)) return;
        unload("another model");
        long size = Marian.size(folder, spec);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        getSystemService(ActivityManager.class).getMemoryInfo(memory);
        long need = (long) (size * memoryFactor());
        if (size > 0 && memory.availMem - need < memory.threshold) {
            throw new TranslatorException("memory", String.format(Locale.ROOT,
                    "There is not enough free memory on this device to load the translator: it needs about %d MB, and %d MB are free.",
                    need / 1_000_000, Math.max(0, memory.availMem - memory.threshold) / 1_000_000));
        }
        long t0 = SystemClock.elapsedRealtimeNanos();
        int threads = Math.max(1, Math.min(4, Runtime.getRuntime().availableProcessors()));
        model = Marian.load(folder, spec, threads);
        Log.i(TAG, String.format(Locale.ROOT, "loaded %s (%d MB of files) in %.0f ms with %d threads, rss %d MB, free %d MB",
                folder.getName(), size >> 20, (SystemClock.elapsedRealtimeNanos() - t0) / 1e6, threads, rss() >> 20,
                memory.availMem >> 20));
    }

    // Debug builds only: tests/android/translator_device.py makes the device look too small with a larger factor.
    private double memoryFactor() {
        if (BuildConfig.DEBUG) {
            File asked = new File(getFilesDir(), "debug-translator-memory-factor");
            try {
                if (asked.isFile()) return Double.parseDouble(new String(Files.readAllBytes(asked.toPath()),
                        StandardCharsets.UTF_8).trim());
            } catch (IOException | NumberFormatException ignored) { /* the measured factor */ }
        }
        return MEMORY_FACTOR;
    }

    private void unload(String why) {
        synchronized (one) {
            if (model == null) return;
            model.close();
            model = null;
            main.removeCallbacks(idle);
            Log.i(TAG, "let the model go: " + why + ", rss " + (rss() >> 20) + " MB");
        }
    }

    /** This process's resident memory, from /proc (debug measurements and the log). */
    static long rss() { return status("VmRSS:"); }

    /** The most this process has held at once. */
    static long peak() { return status("VmHWM:"); }

    private static long status(String key) {
        try {
            for (String line : new String(Files.readAllBytes(new File("/proc/self/status").toPath()), StandardCharsets.UTF_8).split("\n"))
                if (line.startsWith(key)) return Long.parseLong(line.replaceAll("[^0-9]", "")) * 1024;
        } catch (IOException | NumberFormatException ignored) { /* unknown */ }
        return 0;
    }

    @Override public void onCreate() {
        super.onCreate();
        Timing.processStarted("translator");
    }

    @Override public IBinder onBind(Intent intent) { return binder; }

    @Override public boolean onUnbind(Intent intent) {
        // Nothing binds it any more: the page went, or it let the translator go.
        new Thread(() -> unload("the page let it go")).start();
        return false;
    }

    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if (level < ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) return;
        if (busy) { trimmed = true; return; }
        new Thread(() -> unload("Android asked for memory (level " + level + ")")).start();
    }

    @Override public void onLowMemory() {
        super.onLowMemory();
        if (busy) { trimmed = true; return; }
        new Thread(() -> unload("Android is low on memory")).start();
    }

    @Override public void onDestroy() {
        main.removeCallbacks(idle);
        Marian m = model;
        model = null;
        if (m != null) m.close();
        super.onDestroy();
    }
}
