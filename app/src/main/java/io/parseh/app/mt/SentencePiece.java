// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * A unigram SentencePiece model read from its own {@code .spm} file: the encoding as pieces and the decoding of
 * pieces, as SentencePiece 0.2's library does them (Parseh's docs/app.md, "The app's translator": "SentencePiece's
 * encode as pieces, no normalisation added" and "decode pieces").
 *
 * <p>What it does, in SentencePiece's own order: the model's normaliser (its precompiled character map, the dummy
 * prefix, extra spaces removed, spaces as U+2581), then the best path by the pieces' scores over the normalised
 * bytes (an unknown character scored the lowest score less 10), then an unknown run kept as one piece, or, with byte
 * fallback, cut into its UTF-8 bytes as {@code <0xXX>} pieces. Every float sum is a float, as SentencePiece's are, so
 * that two paths of equal score are chosen the same way. tools/opusmt_reference.py holds it to the library on
 * every model's files (app/src/test).
 */
public final class SentencePiece {
    private static final int NORMAL = 1, UNKNOWN = 2, CONTROL = 3, USER_DEFINED = 4, UNUSED = 5, BYTE = 6;
    private static final byte[] SPACE = {(byte) 0xE2, (byte) 0x96, (byte) 0x81}; // U+2581
    private static final String SPACE_SYMBOL = "▁";
    private static final byte[] REPLACEMENT = {(byte) 0xEF, (byte) 0xBF, (byte) 0xBD};

    private final Map<String, Integer> normal = new HashMap<>();   // the pieces a path may use
    private final Map<String, Integer> reserved = new HashMap<>(); // control, unknown and byte pieces
    private final String[] pieces;
    private final int[] types;
    private final float[] scores;
    private final int unkId;
    private final float minScore, maxScore;
    private final int longestPiece; // in bytes
    private final boolean byteFallback, addDummyPrefix, removeExtraWhitespaces, escapeWhitespaces;
    private final String unkSurface;
    private final int[] charsMap;     // the normaliser's double-array trie
    private final byte[] normalised;  // the strings it maps to, each ended by a 0 byte

    public SentencePiece(byte[] model) throws IOException {
        List<String> names = new ArrayList<>();
        List<Integer> kinds = new ArrayList<>();
        List<Float> values = new ArrayList<>();
        byte[] trainer = null, normaliser = null;
        Proto top = new Proto(model);
        while (top.more()) {
            int field = top.field();
            if (field == 1) {
                Proto piece = new Proto(top.bytes());
                String name = "";
                float score = 0;
                int type = NORMAL;
                while (piece.more()) {
                    int f = piece.field();
                    if (f == 1) name = new String(piece.bytes(), StandardCharsets.UTF_8);
                    else if (f == 2) score = piece.float32();
                    else if (f == 3) type = (int) piece.varint();
                    else piece.skip();
                }
                names.add(name);
                values.add(score);
                kinds.add(type);
            } else if (field == 2) trainer = top.bytes();
            else if (field == 3) normaliser = top.bytes();
            else top.skip();
        }
        if (names.isEmpty()) throw new IOException("The SentencePiece model has no pieces");
        int size = names.size();
        pieces = names.toArray(new String[0]);
        types = new int[size];
        scores = new float[size];
        int unk = -1, longest = 0;
        float min = Float.MAX_VALUE, max = Float.MIN_VALUE;
        for (int i = 0; i < size; i++) {
            types[i] = kinds.get(i);
            scores[i] = values.get(i);
            boolean path = types[i] == NORMAL || types[i] == USER_DEFINED || types[i] == UNUSED;
            (path ? normal : reserved).put(pieces[i], i);
            if (path) longest = Math.max(longest, pieces[i].getBytes(StandardCharsets.UTF_8).length);
            if (types[i] == UNKNOWN) unk = i;
            if (types[i] == NORMAL) { min = Math.min(min, scores[i]); max = Math.max(max, scores[i]); }
        }
        if (unk < 0) throw new IOException("The SentencePiece model has no unknown piece");
        unkId = unk;
        minScore = min;
        maxScore = max;
        longestPiece = longest;

        int modelType = 1;
        boolean fallback = false, suffix = false;
        String surface = " ⁇ ";
        if (trainer != null) {
            Proto t = new Proto(trainer);
            while (t.more()) {
                int f = t.field();
                if (f == 3) modelType = (int) t.varint();
                else if (f == 24) suffix = t.varint() != 0;
                else if (f == 35) fallback = t.varint() != 0;
                else if (f == 44) surface = new String(t.bytes(), StandardCharsets.UTF_8);
                else t.skip();
            }
        }
        if (modelType != 1) throw new IOException("Only unigram SentencePiece models are supported");
        if (suffix) throw new IOException("SentencePiece models with spaces as suffixes are not supported");
        byteFallback = fallback;
        unkSurface = surface;

        boolean dummy = true, extra = true, escape = true;
        byte[] map = null;
        if (normaliser != null) {
            Proto n = new Proto(normaliser);
            while (n.more()) {
                int f = n.field();
                if (f == 2) map = n.bytes();
                else if (f == 3) dummy = n.varint() != 0;
                else if (f == 4) extra = n.varint() != 0;
                else if (f == 5) escape = n.varint() != 0;
                else n.skip();
            }
        }
        addDummyPrefix = dummy;
        removeExtraWhitespaces = extra;
        escapeWhitespaces = escape;
        if (map != null && map.length > 0) {
            ByteBuffer blob = ByteBuffer.wrap(map).order(ByteOrder.LITTLE_ENDIAN);
            int trieBytes = blob.getInt(0);
            if (trieBytes < 0 || trieBytes % 4 != 0 || 4 + trieBytes > map.length)
                throw new IOException("The SentencePiece model's character map is damaged");
            charsMap = new int[trieBytes / 4];
            for (int i = 0; i < charsMap.length; i++) charsMap[i] = blob.getInt(4 + 4 * i);
            normalised = Arrays.copyOfRange(map, 4 + trieBytes, map.length);
        } else {
            charsMap = null;
            normalised = null;
        }
    }

    public int unknownId() { return unkId; }

    /** SentencePiece's {@code encode(text, out_type=str)}. */
    public List<String> encode(String text) {
        byte[] s = normalise(text.getBytes(StandardCharsets.UTF_8));
        List<String> out = new ArrayList<>();
        if (s.length == 0) return out;
        int n = s.length;
        float[] best = new float[n + 1];
        int[] from = new int[n + 1];
        int[] id = new int[n + 1];
        Arrays.fill(from, -1);
        from[0] = 0;
        float unkScore = minScore - 10.0f;
        int start = 0;
        while (start < n) {
            float here = best[start];
            int mblen = Math.min(charLength(s[start]), n - start);
            boolean single = false;
            int end = start;
            while (end < n && end - start < longestPiece) {
                end += Math.min(charLength(s[end]), n - end);
                Integer found = normal.get(new String(s, start, end - start, StandardCharsets.UTF_8));
                if (found == null || types[found] == UNUSED) continue;
                int length = end - start;
                float score = types[found] == USER_DEFINED ? (length * maxScore - 0.1f) : scores[found];
                float candidate = score + here;
                if (from[end] == -1 || candidate > best[end]) {
                    best[end] = candidate;
                    from[end] = start;
                    id[end] = found;
                }
                if (!single && length == mblen) single = true;
            }
            if (!single) {
                int target = start + mblen;
                float candidate = unkScore + here;
                if (from[target] == -1 || candidate > best[target]) {
                    best[target] = candidate;
                    from[target] = start;
                    id[target] = unkId;
                }
            }
            start += mblen;
        }
        List<int[]> path = new ArrayList<>(); // {start, end, id}
        for (int end = n; end > 0; end = from[end]) path.add(new int[] {from[end], end, id[end]});
        boolean previousUnknown = false;
        for (int i = path.size() - 1; i >= 0; i--) {
            int[] node = path.get(i);
            boolean unknown = node[2] == unkId;
            if (unknown && byteFallback) {
                for (int b = node[0]; b < node[1]; b++) out.add(String.format("<0x%02X>", s[b] & 0xFF));
            } else {
                String piece = new String(s, node[0], node[1] - node[0], StandardCharsets.UTF_8);
                if (unknown && previousUnknown) out.set(out.size() - 1, out.get(out.size() - 1) + piece);
                else out.add(piece);
            }
            previousUnknown = unknown;
        }
        return out;
    }

    /** SentencePiece's {@code decode_pieces(pieces)}. */
    public String decodePieces(List<String> list) {
        ByteArrayOutputStream text = new ByteArrayOutputStream();
        int byteStart = 0;
        boolean bos = true;
        for (int i = 0; i < list.size(); i++) {
            int id = idOf(list.get(i));
            if (types[id] == BYTE) continue;
            writeBytes(list, byteStart, i, text);
            if (text.size() > 0) bos = false;
            byteStart = i + 1;
            byte[] surface = surface(list.get(i), id, bos).getBytes(StandardCharsets.UTF_8);
            text.write(surface, 0, surface.length);
        }
        writeBytes(list, byteStart, list.size(), text);
        return new String(text.toByteArray(), StandardCharsets.UTF_8);
    }

    private int idOf(String piece) {
        Integer id = normal.get(piece);
        if (id == null) id = reserved.get(piece);
        return id == null ? unkId : id;
    }

    private String surface(String piece, int id, boolean bos) {
        if (types[id] == CONTROL) return "";
        if (types[id] == UNKNOWN) return pieces[id].equals(piece) ? unkSurface : piece;
        if (bos && (addDummyPrefix || removeExtraWhitespaces) && piece.startsWith(SPACE_SYMBOL))
            piece = piece.substring(SPACE_SYMBOL.length());
        return piece.replace(SPACE_SYMBOL, " ");
    }

    // A run of byte pieces: each UTF-8 character they spell, and U+FFFD for each byte that spells none.
    private void writeBytes(List<String> list, int begin, int end, ByteArrayOutputStream text) {
        if (begin >= end) return;
        byte[] bytes = new byte[end - begin];
        for (int i = begin; i < end; i++) bytes[i - begin] = (byte) Integer.parseInt(list.get(i).substring(3, 5), 16);
        int offset = 0;
        while (offset < bytes.length) {
            int length = validCharLength(bytes, offset);
            if (length == 0) { text.write(REPLACEMENT, 0, 3); offset++; }
            else { text.write(bytes, offset, length); offset += length; }
        }
    }

    /** The model's normaliser: SentencePiece's Normalizer::Normalize, as bytes. */
    byte[] normalise(byte[] input) {
        int pos = 0, n = input.length;
        if (removeExtraWhitespaces) {
            while (pos < n) {
                Prefix prefix = normalisePrefix(input, pos);
                if (prefix.out.length != 1 || prefix.out[0] != ' ') break;
                pos += prefix.consumed;
            }
        }
        if (pos >= n) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        if (addDummyPrefix) writeSpace(out);
        boolean previousSpace = removeExtraWhitespaces;
        while (pos < n) {
            Prefix prefix = normalisePrefix(input, pos);
            byte[] sp = prefix.out;
            int skip = 0;
            if (previousSpace) while (skip < sp.length && sp[skip] == ' ') skip++;
            if (skip < sp.length) {
                for (int k = skip; k < sp.length; k++) {
                    if (escapeWhitespaces && sp[k] == ' ') writeSpace(out);
                    else out.write(sp[k]);
                }
                previousSpace = sp[sp.length - 1] == ' ';
            }
            pos += prefix.consumed;
            if (!removeExtraWhitespaces) previousSpace = false;
        }
        byte[] result = out.toByteArray();
        int length = result.length;
        if (removeExtraWhitespaces) {
            byte[] space = escapeWhitespaces ? SPACE : new byte[] {' '};
            while (length >= space.length && endsWith(result, length, space)) length -= space.length;
        }
        return length == result.length ? result : Arrays.copyOf(result, length);
    }

    private void writeSpace(ByteArrayOutputStream out) {
        if (escapeWhitespaces) out.write(SPACE, 0, SPACE.length);
        else out.write(' ');
    }

    private static boolean endsWith(byte[] s, int length, byte[] suffix) {
        for (int i = 0; i < suffix.length; i++) if (s[length - suffix.length + i] != suffix[i]) return false;
        return true;
    }

    private static final class Prefix {
        final int consumed;
        final byte[] out;
        Prefix(int consumed, byte[] out) { this.consumed = consumed; this.out = out; }
    }

    /**
     * The input bytes the longest rule of the character map takes at {@code pos}, and the string it gives; with no
     * rule, the one character itself; U+FFFD for one byte that starts no valid character.
     */
    private Prefix normalisePrefix(byte[] input, int pos) {
        int longest = 0, value = 0;
        if (charsMap != null) {
            int node = 0, results = 0;
            int unit = charsMap[0];
            node ^= offset(unit);
            for (int i = pos; i < input.length; i++) {
                int c = input[i] & 0xFF;
                node ^= c;
                if (node < 0 || node >= charsMap.length) break;
                unit = charsMap[node];
                if (label(unit) != c) break;
                node ^= offset(unit);
                if (hasLeaf(unit)) {
                    if (results < 32 && (longest == 0 || i + 1 - pos > longest)) {
                        longest = i + 1 - pos;
                        value = charsMap[node] & 0x7FFFFFFF;
                    }
                    results++;
                }
            }
        }
        if (longest == 0) {
            int length = validCharLength(input, pos);
            return length == 0 ? new Prefix(1, REPLACEMENT) : new Prefix(length, Arrays.copyOfRange(input, pos, pos + length));
        }
        int end = value;
        while (end < normalised.length && normalised[end] != 0) end++;
        return new Prefix(longest, Arrays.copyOfRange(normalised, value, end));
    }

    private static boolean hasLeaf(int unit) { return ((unit >>> 8) & 1) == 1; }
    private static int label(int unit) { return unit & (0x80000000 | 0xFF); }
    private static int offset(int unit) { return (unit >>> 10) << ((unit & (1 << 9)) >>> 6); }

    private static int charLength(byte lead) {
        int b = lead & 0xFF;
        return b < 0xC0 ? 1 : b < 0xE0 ? 2 : b < 0xF0 ? 3 : 4; // SentencePiece's OneCharLen
    }

    // The length of the valid UTF-8 character at offset, or 0 when the bytes there spell none.
    private static int validCharLength(byte[] s, int offset) {
        int b = s[offset] & 0xFF;
        int length, min;
        if (b < 0x80) return 1;
        else if (b >= 0xC2 && b <= 0xDF) { length = 2; min = 0x80; }
        else if (b >= 0xE0 && b <= 0xEF) { length = 3; min = 0x800; }
        else if (b >= 0xF0 && b <= 0xF4) { length = 4; min = 0x10000; }
        else return 0;
        if (offset + length > s.length) return 0;
        int cp = b & (0xFF >> (length + 1));
        for (int i = 1; i < length; i++) {
            int c = s[offset + i] & 0xFF;
            if ((c & 0xC0) != 0x80) return 0;
            cp = (cp << 6) | (c & 0x3F);
        }
        if (cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return 0;
        return length;
    }

    /** Just enough of protocol buffers' wire format for a SentencePiece model. */
    private static final class Proto {
        private final byte[] b;
        private int pos, wire;
        Proto(byte[] bytes) { b = bytes; }
        boolean more() { return pos < b.length; }
        int field() throws IOException { long key = varint(); wire = (int) (key & 7); return (int) (key >>> 3); }
        long varint() throws IOException {
            long result = 0;
            for (int shift = 0; shift < 64; shift += 7) {
                if (pos >= b.length) throw new IOException("The SentencePiece model is cut short");
                int c = b[pos++] & 0xFF;
                result |= (long) (c & 0x7F) << shift;
                if (c < 0x80) return result;
            }
            throw new IOException("The SentencePiece model is damaged");
        }
        byte[] bytes() throws IOException {
            int length = (int) varint();
            if (length < 0 || pos + length > b.length) throw new IOException("The SentencePiece model is cut short");
            byte[] out = Arrays.copyOfRange(b, pos, pos + length);
            pos += length;
            return out;
        }
        float float32() throws IOException {
            if (pos + 4 > b.length) throw new IOException("The SentencePiece model is cut short");
            float f = ByteBuffer.wrap(b, pos, 4).order(ByteOrder.LITTLE_ENDIAN).getFloat();
            pos += 4;
            return f;
        }
        void skip() throws IOException {
            switch (wire) {
                case 0: varint(); break;
                case 1: pos += 8; break;
                case 2: bytes(); break;
                case 5: pos += 4; break;
                default: throw new IOException("The SentencePiece model is damaged");
            }
        }
    }
}
