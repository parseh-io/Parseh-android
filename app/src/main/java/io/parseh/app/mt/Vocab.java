// SPDX-License-Identifier: GPL-3.0-or-later
package io.parseh.app.mt;

import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/** A Marian vocabulary, vocab.json: one JSON object, piece → id, read both ways. */
final class Vocab {
    final Map<String, Integer> ids = new HashMap<>();
    final String[] pieces;

    Vocab(String json, int size) throws IOException {
        pieces = new String[size];
        Reader r = new Reader(json);
        r.space();
        r.expect('{');
        r.space();
        if (r.peek() == '}') { r.pos++; return; }
        while (true) {
            r.space();
            String piece = r.string();
            r.space();
            r.expect(':');
            r.space();
            int id = r.integer();
            if (id < 0 || id >= size) throw new IOException("vocab.json has an id outside the vocabulary: " + id);
            ids.put(piece, id);
            pieces[id] = piece;
            r.space();
            char c = r.next();
            if (c == '}') break;
            if (c != ',') throw new IOException("vocab.json is not a JSON object of ids");
        }
    }

    private static final class Reader {
        final String s;
        int pos;
        Reader(String s) { this.s = s; }
        char peek() throws IOException { if (pos >= s.length()) throw cut(); return s.charAt(pos); }
        char next() throws IOException { char c = peek(); pos++; return c; }
        void expect(char c) throws IOException { if (next() != c) throw new IOException("vocab.json is not a JSON object of ids"); }
        void space() { while (pos < s.length() && Character.isWhitespace(s.charAt(pos))) pos++; }
        static IOException cut() { return new IOException("vocab.json is cut short"); }
        int integer() throws IOException {
            int start = pos;
            if (pos < s.length() && s.charAt(pos) == '-') pos++;
            while (pos < s.length() && Character.isDigit(s.charAt(pos))) pos++;
            try { return Integer.parseInt(s.substring(start, pos)); }
            catch (NumberFormatException e) { throw new IOException("vocab.json has an id that is not a number"); }
        }
        String string() throws IOException {
            expect('"');
            StringBuilder out = new StringBuilder();
            while (true) {
                char c = next();
                if (c == '"') return out.toString();
                if (c != '\\') { out.append(c); continue; }
                char e = next();
                switch (e) {
                    case '"': case '\\': case '/': out.append(e); break;
                    case 'b': out.append('\b'); break;
                    case 'f': out.append('\f'); break;
                    case 'n': out.append('\n'); break;
                    case 'r': out.append('\r'); break;
                    case 't': out.append('\t'); break;
                    case 'u':
                        if (pos + 4 > s.length()) throw cut();
                        try { out.append((char) Integer.parseInt(s.substring(pos, pos + 4), 16)); }
                        catch (NumberFormatException x) { throw new IOException("vocab.json has a bad \\u escape"); }
                        pos += 4;
                        break;
                    default: throw new IOException("vocab.json has a bad escape");
                }
            }
        }
    }
}
