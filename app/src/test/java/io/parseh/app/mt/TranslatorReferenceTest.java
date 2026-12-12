// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;
import static org.junit.Assume.assumeTrue;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.BeforeClass;
import org.junit.Test;

import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * The app's translator held to the reference (tools/opusmt_reference.py: SentencePiece 0.2.3 and ONNX Runtime 1.32's
 * Python package, driven as Parseh's docs/app.md says) on the real converted models. Needs their folder
 * (-PopusmtDist, by default ../Parseh-translator-models/dist); without it the tests that read them are skipped.
 */
public class TranslatorReferenceTest {
    private static JSONObject reference;
    private static File dist;

    @BeforeClass public static void read() throws Exception {
        try (InputStream in = TranslatorReferenceTest.class.getResourceAsStream("/opusmt-reference.json")) {
            reference = new JSONObject(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
        String where = System.getProperty("parseh.opusmt.dist", "");
        dist = where.isEmpty() ? null : new File(where);
    }

    private static void needModels() {
        assumeTrue("the converted models are not at " + dist, dist != null && dist.isDirectory());
    }

    private static String sha256(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        StringBuilder hex = new StringBuilder();
        for (byte b : md.digest(Files.readAllBytes(f.toPath()))) hex.append(String.format("%02x", b));
        return hex.toString();
    }

    private static List<String> strings(JSONArray a) throws Exception {
        List<String> out = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) out.add(a.getString(i));
        return out;
    }

    /** Every .spm of every model: SentencePiece's pieces for every sentence, and its decoding of pieces. */
    @Test public void sentencePieceMatchesTheLibrary() throws Exception {
        needModels();
        JSONObject spms = reference.getJSONObject("spm");
        Map<String, File> files = new HashMap<>();
        JSONObject models = reference.getJSONObject("models");
        for (String folder : keys(models))
            for (String name : new String[] {"source.spm", "target.spm"})
                files.put(models.getJSONObject(folder).getString(name), new File(new File(dist, folder), name));
        int encoded = 0, decoded = 0;
        List<String> wrong = new ArrayList<>();
        for (String digest : keys(spms)) {
            File file = files.get(digest);
            assertEquals(file + " is not the file of the reference", digest, sha256(file));
            SentencePiece sp = new SentencePiece(Files.readAllBytes(file.toPath()));
            JSONObject cases = spms.getJSONObject(digest);
            JSONArray enc = cases.getJSONArray("encode");
            for (int i = 0; i < enc.length(); i++) {
                JSONObject c = enc.getJSONObject(i);
                List<String> got = sp.encode(c.getString("text"));
                if (!got.equals(strings(c.getJSONArray("pieces"))))
                    wrong.add(file + " encode " + c.getString("text") + ": " + got + " != " + c.getJSONArray("pieces"));
                encoded++;
            }
            JSONArray dec = cases.getJSONArray("decode");
            for (int i = 0; i < dec.length(); i++) {
                JSONObject c = dec.getJSONObject(i);
                String got = sp.decodePieces(strings(c.getJSONArray("pieces")));
                if (!got.equals(c.getString("text")))
                    wrong.add(file + " decode " + c.getJSONArray("pieces") + ": [" + got + "] != [" + c.getString("text") + "]");
                decoded++;
            }
        }
        if (!wrong.isEmpty()) fail(wrong.size() + " differ, of " + (encoded + decoded) + ":\n" + String.join("\n", wrong.subList(0, Math.min(40, wrong.size()))));
        System.out.println("SentencePiece: " + encoded + " encodings and " + decoded + " decodings as the library's, "
                + spms.length() + " models");
    }

    /** Every direction: the input ids, the output ids and the text, as the reference decoded them (greedy). */
    @Test public void everyDirectionTranslatesAsTheReference() throws Exception {
        needModels();
        JSONObject models = reference.getJSONObject("models");
        int sentences = 0;
        for (String folder : keys(models)) {
            JSONObject model = models.getJSONObject(folder);
            File dir = new File(dist, folder);
            for (String name : keys(model.getJSONObject("files")))
                if (name.endsWith(".spm") || name.equals("vocab.json") || name.equals("meta.json"))
                    assertEquals(folder + "/" + name, model.getJSONObject("files").getString(name), sha256(new File(dir, name)));
            Marian marian = null;
            try {
                JSONObject directions = model.getJSONObject("directions");
                for (String direction : keys(directions)) {
                    Spec spec = Spec.of(directions.getJSONObject(direction).getJSONObject("spec"));
                    if (marian == null) {
                        long t0 = System.nanoTime();
                        marian = Marian.load(dir, spec, 1);
                        System.out.printf("%s loaded in %.2f s%n", folder, (System.nanoTime() - t0) / 1e9);
                    }
                    JSONArray cases = directions.getJSONObject(direction).getJSONArray("cases");
                    for (int i = 0; i < cases.length(); i++) {
                        JSONObject c = cases.getJSONObject(i);
                        String text = c.getString("text");
                        long[] inputIds = marian.encode(text, spec);
                        JSONArray want = c.getJSONArray("input_ids");
                        long[] wanted = new long[want.length()];
                        for (int k = 0; k < wanted.length; k++) wanted[k] = want.getLong(k);
                        assertArrayEquals(direction + " input of " + text, wanted, inputIds);
                        long t0 = System.nanoTime();
                        Marian.Output out = marian.translate(text, spec);
                        double seconds = (System.nanoTime() - t0) / 1e9;
                        assertArrayEquals(direction + " ids of " + text, ints(c.getJSONArray("ids")), out.ids);
                        assertEquals(direction + " text of " + text, c.getString("output"), out.text);
                        if (!text.isEmpty()) System.out.printf("  %s %.2f s: %s -> %s%n", direction, seconds, text, out.text);
                        sentences++;
                    }
                }
            } finally {
                if (marian != null) marian.close();
            }
        }
        System.out.println(sentences + " sentences as the reference's");
    }

    /** Beam search and the bar on repeated n-grams, which Parseh does not send today but the contract has. */
    @Test public void beamsAndTheNgramBarAsTheReference() throws Exception {
        needModels();
        JSONArray variants = reference.getJSONArray("variants");
        Map<String, Marian> loaded = new HashMap<>();
        try {
            for (int i = 0; i < variants.length(); i++) {
                JSONObject v = variants.getJSONObject(i);
                Spec spec = Spec.of(v.getJSONObject("spec"));
                String folder = v.getString("model");
                Marian marian = loaded.get(folder);
                if (marian == null) loaded.put(folder, marian = Marian.load(new File(dist, folder), spec, 1));
                Marian.Output out = marian.translate(v.getString("text"), spec);
                String what = folder + " beams " + spec.beams + " no_repeat_ngram " + spec.noRepeatNgram;
                assertArrayEquals(what + " ids", ints(v.getJSONArray("ids")), out.ids);
                assertEquals(what + " text", v.getString("output"), out.text);
            }
        } finally {
            for (Marian m : loaded.values()) m.close();
        }
    }

    /** The same sentence gives the same answer, with ONNX Runtime's threads as the device uses them. */
    @Test public void sameAnswerEveryTimeAndWithThreads() throws Exception {
        needModels();
        JSONObject d = reference.getJSONObject("models").getJSONObject("opus-mt-roa-en").getJSONObject("directions")
                .getJSONObject("it-en");
        Spec spec = Spec.of(d.getJSONObject("spec"));
        JSONObject c = d.getJSONArray("cases").getJSONObject(0);
        try (Marian marian = Marian.load(new File(dist, "opus-mt-roa-en"), spec, 4)) {
            for (int i = 0; i < 3; i++) assertEquals(c.getString("output"), marian.translate(c.getString("text"), spec).text);
        }
    }

    @Test public void aMissingFileIsCodeFiles() throws Exception {
        needModels();
        JSONObject spec = new JSONObject(reference.getJSONObject("models").getJSONObject("opus-mt-tr-en")
                .getJSONObject("directions").getJSONObject("tr-en").getJSONObject("spec").toString());
        spec.put("encoder", "no-such-encoder.onnx");
        try {
            Marian.load(new File(dist, "opus-mt-tr-en"), Spec.of(spec), 1);
            fail("loaded without its encoder");
        } catch (TranslatorException e) {
            assertEquals("files", e.code);
            assertTrue(e.getMessage(), e.getMessage().contains("no-such-encoder.onnx"));
        }
    }

    /** A spec without every key docs/app.md lists, or naming a file outside its folder, is refused. */
    @Test public void anIncompleteSpecIsRefused() throws Exception {
        JSONObject good = reference.getJSONObject("models").getJSONObject("opus-mt-deu_eng_fra_por_spa-itc")
                .getJSONObject("directions").getJSONObject("en-it").getJSONObject("spec");
        Spec spec = Spec.of(good);
        assertEquals(">>ita<<", spec.targetToken);
        assertEquals(Integer.valueOf(754), spec.targetTokenId);
        for (String key : Spec.KEYS) {
            JSONObject less = new JSONObject(good.toString());
            less.remove(key);
            refused(less, key);
        }
        String[][] bad = {{"encoder", "../../secret"}, {"vocab", "/etc/passwd"}, {"decoder_form", "split"},
                {"kind", "nllb"}, {"bar_ids", "[]"}, {"bar_ids", "[45447]"}, {"target_token", ""}, {"beams", "0"}, {"no_repeat_ngram", "-1"}};
        for (String[] b : bad) {
            JSONObject s = new JSONObject(good.toString());
            if (b[1].startsWith("[")) s.put(b[0], new JSONArray(b[1]));
            else if (b[1].matches("-?\\d+")) s.put(b[0], Integer.parseInt(b[1]));
            else s.put(b[0], b[1]);
            refused(s, b[0]);
        }
        assertEquals(Math.min(512, 2 * 11 + 10), spec.cap(11));
    }

    private static void refused(JSONObject spec, String why) {
        try {
            Spec.of(spec);
            fail("a spec was taken without a good " + why);
        } catch (TranslatorException e) {
            assertEquals("runtime", e.code);
        }
    }

    // In the order the reference wrote them (Android's JSONObject, which the tests compile against, has no keySet).
    private static List<String> keys(JSONObject o) {
        List<String> out = new ArrayList<>();
        for (java.util.Iterator<String> it = o.keys(); it.hasNext(); ) out.add(it.next());
        return out;
    }

    private static int[] ints(JSONArray a) throws Exception {
        int[] out = new int[a.length()];
        for (int i = 0; i < out.length; i++) out[i] = a.getInt(i);
        return out;
    }
}
