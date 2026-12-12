// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Arrays;
import java.util.Objects;

/**
 * One model's facts for one direction, as Parseh sends them (docs/app.md, "The app's translator", the {@code spec}:
 * lib/getopusmt.py spec()). Every key is required, as Parseh's stand-in for the app (tests/app_bridge.js) requires
 * them; a spec that lacks one, or names a file outside the model's folder, is refused with the code "runtime".
 */
public final class Spec {
    static final String[] KEYS = {"kind", "format", "direction", "encoder", "decoder", "decoder_form", "source_spm",
            "target_spm", "vocab", "vocab_size", "pad_id", "eos_id", "unk_id", "decoder_start_id", "bar_ids",
            "target_token", "target_token_id", "layers", "heads", "head_dim", "d_model", "max_len", "max_ratio",
            "max_extra", "beams", "no_repeat_ngram"};

    public final String direction, encoder, decoder, sourceSpm, targetSpm, vocab, targetToken;
    public final int format, vocabSize, padId, eosId, unkId, decoderStartId, layers, heads, headDim, dModel, maxLen,
            maxExtra, beams, noRepeatNgram;
    public final Integer targetTokenId;
    public final double maxRatio;
    public final int[] barIds;

    private Spec(JSONObject s) throws Exception {
        for (String key : KEYS)
            if (!s.has(key)) throw refused("a model's spec lacks " + key);
        if (!"marian".equals(s.get("kind"))) throw refused("the model kind " + s.get("kind") + " is not one this app decodes");
        if (!"merged".equals(s.get("decoder_form"))) throw refused("the decoder must be the merged one");
        format = s.getInt("format");
        if (format != 1) throw refused("this app reads the models' facts of format 1, not " + format);
        direction = s.getString("direction");
        encoder = file(s, "encoder");
        decoder = file(s, "decoder");
        sourceSpm = file(s, "source_spm");
        targetSpm = file(s, "target_spm");
        vocab = file(s, "vocab");
        vocabSize = positive(s, "vocab_size");
        padId = id(s, "pad_id");
        eosId = id(s, "eos_id");
        unkId = id(s, "unk_id");
        decoderStartId = id(s, "decoder_start_id");
        JSONArray bars = s.getJSONArray("bar_ids");
        barIds = new int[bars.length()];
        for (int i = 0; i < barIds.length; i++) {
            barIds[i] = bars.getInt(i);
            if (barIds[i] < 0 || barIds[i] >= vocabSize) throw refused("a barred id is outside the vocabulary");
        }
        if (Arrays.stream(barIds).noneMatch(b -> b == padId)) throw refused("the pad id must be barred from the output");
        if (Arrays.stream(barIds).noneMatch(b -> b == unkId)) throw refused("the unknown id must be barred from the output");
        targetToken = s.getString("target_token");
        targetTokenId = s.isNull("target_token_id") ? null : s.getInt("target_token_id");
        if (targetToken.isEmpty() != (targetTokenId == null)) throw refused("a target token comes with its id");
        if (targetTokenId != null && (targetTokenId < 0 || targetTokenId >= vocabSize))
            throw refused("the target token's id is outside the vocabulary");
        layers = positive(s, "layers");
        heads = positive(s, "heads");
        headDim = positive(s, "head_dim");
        dModel = positive(s, "d_model");
        maxLen = positive(s, "max_len");
        maxRatio = s.getDouble("max_ratio");
        maxExtra = s.getInt("max_extra");
        if (!(maxRatio >= 0) || maxExtra < 0) throw refused("the output's length cap is not a length");
        beams = positive(s, "beams");
        if (beams > 16) throw refused("a beam wider than 16 is not decoded here");
        noRepeatNgram = s.getInt("no_repeat_ngram");
        if (noRepeatNgram < 0) throw refused("no_repeat_ngram is 0 or more");
    }

    public static Spec of(JSONObject s) throws TranslatorException {
        try {
            return new Spec(s);
        } catch (TranslatorException e) {
            throw e;
        } catch (Exception e) {
            throw refused("the model's spec could not be read: " + e.getMessage());
        }
    }

    /** The output's length cap: min(max_len, floor(max_ratio × n) + max_extra), n the input's ids. */
    public int cap(int inputIds) {
        return (int) Math.min(maxLen, Math.floor(maxRatio * inputIds) + maxExtra);
    }

    /** What makes two specs load the same model: the files, not the direction or the decoding. */
    String files() {
        return String.join("\n", encoder, decoder, sourceSpm, targetSpm, vocab);
    }

    private int id(JSONObject s, String key) throws Exception {
        int v = s.getInt(key);
        if (v < 0 || v >= vocabSize) throw refused(key + " is outside the vocabulary");
        return v;
    }

    private static int positive(JSONObject s, String key) throws Exception {
        int v = s.getInt(key);
        if (v <= 0) throw refused(key + " must be above 0");
        return v;
    }

    // A file of the model's own folder: a plain name, never a path.
    private static String file(JSONObject s, String key) throws Exception {
        String name = s.getString(key);
        if (name.isEmpty() || name.equals(".") || name.equals("..") || name.contains("/") || name.contains("\\")
                || name.indexOf('\0') >= 0)
            throw refused("the model's " + key + " must be a file of its own folder");
        return name;
    }

    private static TranslatorException refused(String why) {
        return new TranslatorException("runtime", "The translator was given a model it cannot use: " + why + ".");
    }

    @Override public boolean equals(Object o) { return o instanceof Spec && ((Spec) o).files().equals(files()); }
    @Override public int hashCode() { return Objects.hash(files()); }
}
