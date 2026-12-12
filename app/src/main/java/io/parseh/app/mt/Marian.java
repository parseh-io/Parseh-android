// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OnnxTensorLike;
import ai.onnxruntime.OnnxValue;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

import java.io.File;
import java.io.IOException;
import java.nio.FloatBuffer;
import java.nio.LongBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/**
 * One OPUS-MT model (Marian, exported by optimum with a merged decoder and quantised to 8 bits) in ONNX Runtime,
 * encoding and decoding exactly as Parseh's docs/app.md, "The app's translator", says.
 *
 * <p>Encoding: the target token's id first where the direction has one, then the sentence's SentencePiece pieces
 * (source.spm) mapped through vocab.json (a piece not in it is unk_id), then eos_id; the attention mask all 1.
 * Decoding: the merged decoder, step 0 without its cache and with empty past key values, each later step with the
 * last id and the past of the step before (the encoder's part from step 0); the barred ids' logits at -inf at
 * every step, and the ids that would repeat an n-gram when {@code no_repeat_ngram} is above 0; greedy for one beam,
 * beam search otherwise; to eos_id or the length cap. The text: the ids without pad, eos and {@code >>xx<<}, back to
 * pieces through vocab.json, joined by target.spm. Nothing is sampled: the same sentence gives the same answer.
 *
 * <p>Not thread-safe: TranslatorService calls it one call at a time.
 */
public final class Marian implements AutoCloseable {
    public static final String ENGINE = "onnxruntime";

    private final OrtEnvironment env;
    private final OrtSession encoder, decoder;
    private final SentencePiece source, target;
    private final Vocab vocab;
    private final Set<String> decoderInputs;
    private final int layers, heads, headDim, vocabSize;
    public final String key;
    public final long bytes;

    private Marian(File folder, Spec spec, int threads) throws TranslatorException {
        File enc = need(folder, spec.encoder), dec = need(folder, spec.decoder);
        File src = need(folder, spec.sourceSpm), tgt = need(folder, spec.targetSpm), voc = need(folder, spec.vocab);
        key = key(folder, spec);
        bytes = enc.length() + dec.length();
        layers = spec.layers;
        heads = spec.heads;
        headDim = spec.headDim;
        vocabSize = spec.vocabSize;
        try {
            source = new SentencePiece(Files.readAllBytes(src.toPath()));
            target = new SentencePiece(Files.readAllBytes(tgt.toPath()));
            vocab = new Vocab(new String(Files.readAllBytes(voc.toPath()), StandardCharsets.UTF_8), spec.vocabSize);
        } catch (IOException e) {
            throw new TranslatorException("files", "A file of the translator could not be read: " + e.getMessage(), e);
        }
        env = OrtEnvironment.getEnvironment();
        OrtSession e = null, d = null;
        try {
            OrtSession.SessionOptions options = new OrtSession.SessionOptions();
            options.setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT);
            if (threads > 0) options.setIntraOpNumThreads(threads);
            options.setInterOpNumThreads(1);
            e = env.createSession(enc.getPath(), options);
            d = env.createSession(dec.getPath(), options);
            options.close();
        } catch (OrtException x) {
            closeQuietly(e);
            closeQuietly(d);
            throw failure(x, "load");
        } catch (OutOfMemoryError x) {
            closeQuietly(e);
            closeQuietly(d);
            throw new TranslatorException("memory", "There is not enough free memory on this device to load the translator.", x);
        }
        encoder = e;
        decoder = d;
        decoderInputs = new HashSet<>(decoder.getInputNames());
        for (String name : decoderInputs) {
            if (!name.equals("input_ids") && !name.equals("encoder_hidden_states") && !name.equals("encoder_attention_mask")
                    && !name.equals("use_cache_branch") && !name.startsWith("past_key_values.")) {
                close();
                throw new TranslatorException("runtime", "The translator's decoder asks for an input this app does not give: " + name + ".");
            }
        }
        if (!decoderInputs.contains("use_cache_branch")) {
            close();
            throw new TranslatorException("runtime", "The translator's decoder is not the merged one this app decodes with.");
        }
    }

    /** Loads the model of {@code folder} with the files the spec names. */
    public static Marian load(File folder, Spec spec, int threads) throws TranslatorException {
        return new Marian(folder, spec, threads);
    }

    /** What identifies a loaded model: its folder, its files, and their sizes and times. */
    public static String key(File folder, Spec spec) {
        StringBuilder k = new StringBuilder(folder.getAbsolutePath());
        for (String name : spec.files().split("\n")) {
            File f = new File(folder, name);
            k.append('\n').append(name).append(' ').append(f.length()).append(' ').append(f.lastModified());
        }
        return k.toString();
    }

    /** The sizes of the files that take memory once loaded, before loading them. */
    public static long size(File folder, Spec spec) {
        return new File(folder, spec.encoder).length() + new File(folder, spec.decoder).length();
    }

    private static File need(File folder, String name) throws TranslatorException {
        File f = new File(folder, name);
        if (!f.isFile() || !f.canRead() || f.length() == 0)
            throw new TranslatorException("files", "A file of the translator is missing or cannot be read: " + name + ".");
        return f;
    }

    /** The output of one sentence: its ids (without the end) and its text. */
    public static final class Output {
        public final int[] ids;
        public final String text;
        Output(int[] ids, String text) { this.ids = ids; this.text = text; }
    }

    /** The ids the encoder is given for {@code text}: empty when the text has no pieces at all. */
    public long[] encode(String text, Spec spec) {
        List<String> pieces = source.encode(text);
        if (pieces.isEmpty()) return new long[0];
        int extra = spec.targetTokenId == null ? 0 : 1;
        long[] ids = new long[pieces.size() + extra + 1];
        if (extra == 1) ids[0] = spec.targetTokenId;
        for (int i = 0; i < pieces.size(); i++) {
            Integer id = vocab.ids.get(pieces.get(i));
            ids[i + extra] = id == null ? spec.unkId : id;
        }
        ids[ids.length - 1] = spec.eosId;
        return ids;
    }

    public Output translate(String text, Spec spec) throws TranslatorException {
        long[] ids = encode(text, spec);
        if (ids.length == 0) return new Output(new int[0], "");
        List<AutoCloseable> held = new ArrayList<>();
        try {
            OnnxTensor input = hold(held, OnnxTensor.createTensor(env, LongBuffer.wrap(ids), new long[] {1, ids.length}));
            long[] ones = new long[ids.length];
            Arrays.fill(ones, 1);
            OnnxTensor mask = hold(held, OnnxTensor.createTensor(env, LongBuffer.wrap(ones), new long[] {1, ids.length}));
            Map<String, OnnxTensorLike> in = new HashMap<>();
            in.put("input_ids", input);
            in.put("attention_mask", mask);
            OrtSession.Result encoded = hold(held, encoder.run(in));
            OnnxValue hidden = encoded.get("last_hidden_state").orElse(encoded.get(0));
            OnnxTensor empty = hold(held, OnnxTensor.createTensor(env, FloatBuffer.allocate(0), new long[] {1, heads, 0, headDim}));
            Decoding run = new Decoding(spec, (OnnxTensor) hidden, mask, empty, held);
            int limit = spec.cap(ids.length);
            int[] out = spec.beams > 1 ? run.beam(limit) : run.greedy(limit);
            return new Output(out, text(out, spec));
        } catch (OrtException x) {
            throw failure(x, "translate");
        } catch (OutOfMemoryError x) {
            throw new TranslatorException("memory", "There is not enough free memory on this device to translate.", x);
        } finally {
            for (int i = held.size() - 1; i >= 0; i--) closeQuietly(held.get(i));
        }
    }

    private String text(int[] out, Spec spec) {
        List<String> pieces = new ArrayList<>();
        for (int id : out) {
            if (id == spec.padId || id == spec.eosId) continue;
            String piece = vocab.pieces[id];
            if (piece == null || (piece.startsWith(">>") && piece.endsWith("<<"))) continue;
            pieces.add(piece);
        }
        return target.decodePieces(pieces);
    }

    /** One sentence's decoding: the encoder's output, the past of each step, and what is to be closed at the end. */
    private final class Decoding {
        final Spec spec;
        final OnnxTensor hidden, mask, empty;
        final List<AutoCloseable> held;
        final Map<String, OnnxTensorLike> encoderPast = new HashMap<>();

        Decoding(Spec spec, OnnxTensor hidden, OnnxTensor mask, OnnxTensor empty, List<AutoCloseable> held) {
            this.spec = spec; this.hidden = hidden; this.mask = mask; this.empty = empty; this.held = held;
        }

        /** One run of the merged decoder: the next logits (barred ids at -inf) and the run's own outputs. */
        float[] step(int token, OrtSession.Result past, boolean first, OrtSession.Result[] result) throws OrtException {
            Map<String, OnnxTensorLike> feed = new HashMap<>();
            OnnxTensor ids = OnnxTensor.createTensor(env, LongBuffer.wrap(new long[] {token}), new long[] {1, 1});
            OnnxTensor cache = OnnxTensor.createTensor(env, new boolean[] {!first});
            try {
                feed.put("input_ids", ids);
                feed.put("encoder_hidden_states", hidden);
                feed.put("encoder_attention_mask", mask);
                feed.put("use_cache_branch", cache);
                for (int i = 0; i < layers; i++) {
                    for (String kv : new String[] {"key", "value"}) {
                        String d = "past_key_values." + i + ".decoder." + kv, e = "past_key_values." + i + ".encoder." + kv;
                        feed.put(d, first ? empty : tensor(past, "present." + i + ".decoder." + kv));
                        feed.put(e, first ? empty : encoderPast.get(e));
                    }
                }
                feed.keySet().retainAll(decoderInputs);
                OrtSession.Result res = decoder.run(feed);
                result[0] = res;
                if (first) {
                    for (int i = 0; i < layers; i++)
                        for (String kv : new String[] {"key", "value"})
                            encoderPast.put("past_key_values." + i + ".encoder." + kv, tensor(res, "present." + i + ".encoder." + kv));
                }
                OnnxTensor logits = tensor(res, "logits");
                long[] shape = logits.getInfo().getShape();
                if (shape[shape.length - 1] != vocabSize)
                    throw new OrtException("the decoder's logits have " + shape[shape.length - 1] + " ids, not " + vocabSize);
                FloatBuffer all = logits.getFloatBuffer();
                float[] row = new float[vocabSize];
                all.position(all.limit() - vocabSize);
                all.get(row);
                for (int b : spec.barIds) row[b] = Float.NEGATIVE_INFINITY;
                return row;
            } finally {
                ids.close();
                cache.close();
            }
        }

        OnnxTensor tensor(OrtSession.Result res, String name) throws OrtException {
            Optional<OnnxValue> v = res.get(name);
            if (!v.isPresent() || !(v.get() instanceof OnnxTensor)) throw new OrtException("the decoder gave no " + name);
            return (OnnxTensor) v.get();
        }

        int[] greedy(int limit) throws OrtException {
            List<Integer> out = new ArrayList<>();
            int token = spec.decoderStartId;
            OrtSession.Result previous = null;
            for (int step = 0; step < limit; step++) {
                OrtSession.Result[] res = new OrtSession.Result[1];
                float[] logits;
                try {
                    logits = step(token, previous, step == 0, res);
                } finally {
                    if (res[0] != null) held.add(res[0]);
                }
                for (int b : barred(out)) logits[b] = Float.NEGATIVE_INFINITY;
                token = 0;
                for (int i = 1; i < logits.length; i++) if (logits[i] > logits[token]) token = i;
                // The step before is no longer needed, but step 0's holds the encoder's past for every step.
                if (previous != null && step > 1) { held.remove(previous); previous.close(); }
                previous = res[0];
                if (token == spec.eosId) break;
                out.add(token);
            }
            return out.stream().mapToInt(Integer::intValue).toArray();
        }

        /**
         * Beam search of width {@code beams}, as tools/opusmt_reference.py does it: log-probabilities summed; the best
         * 2 × beams ids of each beam are candidates, taken by score, then the beam's order, then the id; an end makes a
         * finished hypothesis scored by its sum over its length (its ids, the end included), any other id an alive
         * beam, until {@code beams} are alive; it stops when {@code beams} are finished and the best alive could not
         * pass the worst of them, when none is alive, or at the cap (the alive ones then finish, scored over their ids).
         */
        int[] beam(int limit) throws OrtException {
            int width = spec.beams;
            List<Beam> alive = new ArrayList<>();
            alive.add(new Beam(0.0, new ArrayList<>(), null));
            List<Finished> finished = new ArrayList<>();
            List<OrtSession.Result> previousMade = new ArrayList<>();
            boolean stopped = false;
            for (int step = 0; step < limit; step++) {
                List<Candidate> candidates = new ArrayList<>();
                List<OrtSession.Result> made = new ArrayList<>();
                for (int order = 0; order < alive.size(); order++) {
                    Beam beam = alive.get(order);
                    int token = beam.out.isEmpty() ? spec.decoderStartId : beam.out.get(beam.out.size() - 1);
                    OrtSession.Result[] res = new OrtSession.Result[1];
                    float[] logits;
                    try {
                        logits = step(token, beam.past, step == 0, res);
                    } finally {
                        if (res[0] != null) { held.add(res[0]); made.add(res[0]); }
                    }
                    for (int b : barred(beam.out)) logits[b] = Float.NEGATIVE_INFINITY;
                    double max = Double.NEGATIVE_INFINITY;
                    for (float l : logits) max = Math.max(max, l);
                    double sum = 0;
                    for (float l : logits) sum += Math.exp((double) l - max);
                    double lse = max + Math.log(sum);
                    Integer[] order2 = new Integer[logits.length];
                    for (int i = 0; i < order2.length; i++) order2[i] = i;
                    final float[] l = logits;
                    Arrays.sort(order2, (a, b) -> {
                        int c = Double.compare((double) l[b], (double) l[a]);
                        return c != 0 ? c : Integer.compare(a, b);
                    });
                    for (int k = 0; k < Math.min(2 * width, order2.length); k++) {
                        int t = order2[k];
                        candidates.add(new Candidate(beam.score + ((double) logits[t] - lse), order, t, beam.out, res[0]));
                    }
                }
                candidates.sort(Comparator.comparingDouble((Candidate c) -> -c.total)
                        .thenComparingInt(c -> c.order).thenComparingInt(c -> c.token));
                List<Beam> next = new ArrayList<>();
                for (Candidate c : candidates) {
                    if (c.token == spec.eosId) finished.add(new Finished(c.total / (c.out.size() + 1), c.out));
                    else {
                        List<Integer> out = new ArrayList<>(c.out);
                        out.add(c.token);
                        next.add(new Beam(c.total, out, c.past));
                    }
                    if (next.size() == width) break;
                }
                // The pasts no beam goes on from are let go: the step before's all (its children have their own
                // now), and this step's that no beam took. Step 0's holds the encoder's past for every step: kept.
                Set<OrtSession.Result> kept = new HashSet<>();
                for (Beam b : next) kept.add(b.past);
                if (step == 0 && !made.isEmpty()) firstStep = made.get(0);
                for (OrtSession.Result r : previousMade) release(r);
                previousMade = new ArrayList<>();
                for (OrtSession.Result r : made) {
                    if (kept.contains(r)) previousMade.add(r);
                    else release(r);
                }
                alive = next;
                finished.sort(Comparator.comparingDouble((Finished f) -> -f.score));
                if (finished.size() > width) finished = new ArrayList<>(finished.subList(0, width));
                if (finished.size() == width && !alive.isEmpty()
                        && alive.get(0).score / (alive.get(0).out.size() + 1) <= finished.get(width - 1).score) {
                    stopped = true;
                    break;
                }
                if (alive.isEmpty()) { stopped = true; break; }
            }
            if (!stopped) {
                for (Beam b : alive) finished.add(new Finished(b.score / b.out.size(), b.out));
                finished.sort(Comparator.comparingDouble((Finished f) -> -f.score));
            }
            if (finished.isEmpty()) return new int[0];
            return finished.get(0).out.stream().mapToInt(Integer::intValue).toArray();
        }

        private OrtSession.Result firstStep;

        private void release(OrtSession.Result r) {
            if (r == firstStep || !held.remove(r)) return;
            r.close();
        }

        /** The ids that would repeat an n-gram of {@code no_repeat_ngram} ids already in the output. */
        Set<Integer> barred(List<Integer> out) {
            int k = spec.noRepeatNgram;
            Set<Integer> bar = new HashSet<>();
            if (k <= 0 || out.size() < k - 1) return bar;
            if (k == 1) { bar.addAll(out); return bar; }
            List<Integer> tail = out.subList(out.size() - (k - 1), out.size());
            for (int i = 0; i + k - 1 < out.size(); i++)
                if (out.subList(i, i + k - 1).equals(tail)) bar.add(out.get(i + k - 1));
            return bar;
        }
    }

    private static final class Beam {
        final double score;
        final List<Integer> out;
        final OrtSession.Result past;
        Beam(double score, List<Integer> out, OrtSession.Result past) { this.score = score; this.out = out; this.past = past; }
    }

    private static final class Candidate {
        final double total;
        final int order, token;
        final List<Integer> out;
        final OrtSession.Result past;
        Candidate(double total, int order, int token, List<Integer> out, OrtSession.Result past) {
            this.total = total; this.order = order; this.token = token; this.out = out; this.past = past;
        }
    }

    private static final class Finished {
        final double score;
        final List<Integer> out;
        Finished(double score, List<Integer> out) { this.score = score; this.out = out; }
    }

    private static <T extends AutoCloseable> T hold(List<AutoCloseable> held, T value) {
        held.add(value);
        return value;
    }

    private static void closeQuietly(AutoCloseable c) {
        if (c == null) return;
        try { c.close(); } catch (Exception ignored) { /* already closed */ }
    }

    // ONNX Runtime's failure in a person's words, with the code Parseh's page reads.
    private static TranslatorException failure(OrtException x, String when) {
        String said = String.valueOf(x.getMessage());
        String lower = said.toLowerCase(java.util.Locale.ROOT);
        if (lower.contains("bad_alloc") || lower.contains("bad alloc") || lower.contains("failed to allocate")
                || lower.contains("out of memory"))
            return new TranslatorException("memory", "There is not enough free memory on this device to "
                    + (when.equals("load") ? "load the translator." : "translate."), x);
        OrtException.OrtErrorCode code = x.getCode();
        if (when.equals("load") && (code == OrtException.OrtErrorCode.ORT_NO_SUCHFILE
                || code == OrtException.OrtErrorCode.ORT_INVALID_PROTOBUF || code == OrtException.OrtErrorCode.ORT_INVALID_GRAPH
                || code == OrtException.OrtErrorCode.ORT_NO_MODEL))
            return new TranslatorException("files", "A file of the translator could not be read as a model: " + said, x);
        return new TranslatorException("runtime", "The translator stopped: " + said, x);
    }

    @Override public void close() {
        closeQuietly(encoder);
        closeQuietly(decoder);
    }
}
