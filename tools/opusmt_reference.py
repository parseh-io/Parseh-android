#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reference the app's translator is held to (app/src/test/resources/opusmt-reference.json).

The app's translator (app/src/main/java/io/parseh/app/mt/) reimplements in Java what Parseh's docs/app.md
"The app's translator" asks: SentencePiece's encoding and decoding of the models' own .spm files, and Marian's
decoding with ONNX Runtime. This tool writes what the reference implementations answer for the same files:
SentencePiece's own library (pieces of many sentences, in every language, through every .spm) and ONNX Runtime's
Python package driven step by step as docs/app.md says (the ids and the text of each direction's sentences, greedy,
and the same with a beam and the n-gram bar, which Parseh does not send today but the contract has).

Each model's spec is the one Parseh sends: lib/getopusmt.py spec() of the Parseh checkout given, read from the
model's meta.json in the converted folder.

Run it in a disposable environment made from ../Parseh-translator-models/requirements-check.txt
(sentencepiece 0.2.3, onnxruntime 1.32.0, numpy), never in the app's build:

    python3 tools/opusmt_reference.py --dist ../Parseh-translator-models/dist --checkout ../Parseh \
        --output app/src/test/resources/opusmt-reference.json
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

# Every language Parseh has an OPUS-MT model from, and the hard cases SentencePiece's normaliser and its
# unknown pieces meet: extra and odd spaces, full-width forms, combining accents, the zero-width non-joiner,
# emoji, characters no model knows (one and several in a row), digits and punctuation of each script.
SENTENCES = {
    "en": ["The children are reading a book in the garden.", "  Hello,   world!  ", "It costs 3.50 € (VAT incl.).",
           "ＦＵＬＬＷＩＤＴＨ letters and ① ② ③.", "tab\there\nnewline", "I ❤ pizza 😀 a lot.",
           "Unknown 𓀀𓀁 signs.", "Don't stop — it's \"quoted\" and «guillemets».", "ﬁne ligatures and café vs café.",
           "Mr. Smith arrived at 10:45 p.m. on 2026-12-12."],
    "fa": ["بچه‌ها در باغ کتاب می‌خوانند.", "من فردا به تهران می‌روم؟", "قیمتش ۳۵۰ هزار تومان است.",
           "كتاب يك عربي است ولي کتاب فارسی.", "«سلام» گفت و رفت."],
    "ar": ["يقرأ الأطفال كتابا في الحديقة.", "هل ستأتي غداً؟", "الكتـــاب على الطاولة ١٢٣.", "قالَ المعلّمُ: «ادرسوا»."],
    "de": ["Die Kinder lesen im Garten ein Buch.", "Straße, Größe und Ärger – ganz normal.", "„Wirklich?“, fragte sie."],
    "fr": ["Les enfants lisent un livre dans le jardin.", "« Où es-tu ? » demanda-t-il.", "Ça coûte 12,50 €."],
    "es": ["Los niños leen un libro en el jardín.", "¿Dónde está la estación?", "¡Qué día más bonito!"],
    "it": ["I bambini leggono un libro in giardino.", "Perché l'hai fatto?", "È già così tardi…"],
    "ca": ["Els nens llegeixen un llibre al jardí.", "L'àvia té setanta-cinc anys.", "Col·legi i paral·lel."],
    "tr": ["Çocuklar bahçede kitap okuyor.", "İstanbul'a gidiyor musun?", "Işık ılık, iğne ışıl ışıl."],
    "zh": ["孩子们在花园里看书。", "你明天去北京吗？", "这个１２３元，太贵了！", "他說：「你好」。"],
    "hi": ["बच्चे बगीचे में किताब पढ़ रहे हैं।", "क्या आप कल आएँगे?", "ज़रूर, फ़ोन करना।"],
    "ja": ["子供たちは庭で本を読んでいます。"],
}
# What a sentence of each direction is translated from in the reference: the first two of its language.
TRANSLATED = 2
# The variations of the contract Parseh does not send today, held to the same reference on one direction each.
VARIANTS = [{"beams": 3}, {"no_repeat_ngram": 2}, {"beams": 2, "no_repeat_ngram": 3}, {"no_repeat_ngram": 1}]
# ...with a sentence that repeats itself, where the bar on repeated n-grams changes the output.
REPEATS = {"en": "Yes, yes, yes, yes, yes, yes, yes, yes, the cat, the cat, the cat!",
           "tr": "Evet, evet, evet, evet, evet, evet, evet, kedi, kedi, kedi!",
           "fa": "بله، بله، بله، بله، بله، بله، گربه، گربه، گربه!"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spec_of(getopusmt, folder, direction):
    return getopusmt.spec(folder, direction)


class Reference:
    """docs/app.md's encoding and decoding, in Python, with SentencePiece's and ONNX Runtime's own libraries."""

    def __init__(self, folder, spec):
        import numpy as np
        import onnxruntime as ort
        import sentencepiece as spm
        self.np, self.spec = np, spec
        self.src = spm.SentencePieceProcessor(model_file=str(folder / spec["source_spm"]))
        self.tgt = spm.SentencePieceProcessor(model_file=str(folder / spec["target_spm"]))
        self.vocab = json.loads((folder / spec["vocab"]).read_text(encoding="utf-8"))
        self.pieces = {i: p for p, i in self.vocab.items()}
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        so.intra_op_num_threads = 1
        self.enc = ort.InferenceSession(str(folder / spec["encoder"]), so, providers=["CPUExecutionProvider"])
        self.dec = ort.InferenceSession(str(folder / spec["decoder"]), so, providers=["CPUExecutionProvider"])
        self.dec_inputs = [i.name for i in self.dec.get_inputs()]
        self.dec_outputs = [o.name for o in self.dec.get_outputs()]

    def encode(self, text):
        s = self.spec
        ids = [s["target_token_id"]] if s["target_token_id"] is not None else []
        ids += [self.vocab.get(p, s["unk_id"]) for p in self.src.encode(text, out_type=str)]
        return ids + [s["eos_id"]]

    def step(self, token, hidden, mask, past, first):
        np = self.np
        feed = {"input_ids": np.array([[token]], dtype=np.int64), "encoder_hidden_states": hidden,
                "encoder_attention_mask": mask, "use_cache_branch": np.array([not first]), **past}
        res = dict(zip(self.dec_outputs, self.dec.run(None, {k: feed[k] for k in self.dec_inputs})))
        logits = res["logits"][0, -1].astype(np.float32).copy()
        for b in self.spec["bar_ids"]:
            logits[b] = -np.inf
        return logits, res

    def next_past(self, res, past, first):
        s = self.spec
        out = dict(past)
        for i in range(s["layers"]):
            for kv in ("key", "value"):
                out["past_key_values.%d.decoder.%s" % (i, kv)] = res["present.%d.decoder.%s" % (i, kv)]
                if first:
                    out["past_key_values.%d.encoder.%s" % (i, kv)] = res["present.%d.encoder.%s" % (i, kv)]
        return out

    def barred(self, out):
        k = self.spec["no_repeat_ngram"]
        if k <= 0 or len(out) < k - 1:
            return set()
        if k == 1:
            return set(out)
        tail = out[len(out) - (k - 1):]
        return {out[i + k - 1] for i in range(len(out) - k + 1) if out[i:i + k - 1] == tail}

    def translate(self, text):
        np, s = self.np, self.spec
        if not text.strip():
            return [], ""
        ids = self.encode(text)
        x = np.array([ids], dtype=np.int64)
        mask = np.ones_like(x)
        hidden = self.enc.run(None, {"input_ids": x, "attention_mask": mask})[0]
        empty = np.zeros((1, s["heads"], 0, s["head_dim"]), dtype=np.float32)
        past = {"past_key_values.%d.%s.%s" % (i, kind, kv): empty
                for i in range(s["layers"]) for kind in ("decoder", "encoder") for kv in ("key", "value")}
        limit = min(s["max_len"], int(math.floor(s["max_ratio"] * len(ids))) + s["max_extra"])
        out = self.beam(hidden, mask, past, limit) if s["beams"] > 1 else self.greedy(hidden, mask, past, limit)
        return out, self.text(out)

    def greedy(self, hidden, mask, past, limit):
        np, s = self.np, self.spec
        out, token = [], s["decoder_start_id"]
        for step in range(limit):
            logits, res = self.step(token, hidden, mask, past, step == 0)
            for b in self.barred(out):
                logits[b] = -np.inf
            token = int(logits.argmax())
            past = self.next_past(res, past, step == 0)
            if token == s["eos_id"]:
                break
            out.append(token)
        return out

    def beam(self, hidden, mask, past, limit):
        """Beam search of width `beams`: log-probabilities summed, a finished hypothesis scored by its sum over
        its length (its tokens, the end included); `beams` alive at each step; it stops when `beams` are finished
        and no alive one, at its best, could pass the worst of them, or at the cap (the alive ones then finish)."""
        np, s = self.np, self.spec
        width = s["beams"]
        alive = [(0.0, [], past)]  # (sum of log-probabilities, tokens, past)
        finished = []  # (score, tokens)
        for step in range(limit):
            candidates = []
            for order, (score, out, bpast) in enumerate(alive):
                token = out[-1] if out else s["decoder_start_id"]
                logits, res = self.step(token, hidden, mask, bpast, step == 0)
                for b in self.barred(out):
                    logits[b] = -np.inf
                wide = logits.astype(np.float64)
                m = float(wide.max())
                logp = wide - (m + math.log(float(np.sum(np.exp(wide - m)))))
                top = np.argsort(-logp, kind="stable")[:2 * width]
                nxt = self.next_past(res, bpast, step == 0)
                for t in top:
                    candidates.append((score + float(logp[t]), order, int(t), out, nxt))
            candidates.sort(key=lambda c: (-c[0], c[1], c[2]))
            alive = []
            for total, _order, t, out, nxt in candidates:
                if t == s["eos_id"]:
                    finished.append((total / (len(out) + 1), out))
                else:
                    alive.append((total, out + [t], nxt))
                if len(alive) == width:
                    break
            finished.sort(key=lambda f: -f[0])
            finished = finished[:width]
            if len(finished) == width and alive and alive[0][0] / (len(alive[0][1]) + 1) <= finished[-1][0]:
                break
            if not alive:
                break
        else:
            for total, out, _p in alive:
                finished.append((total / len(out), out))
            finished.sort(key=lambda f: -f[0])
        return finished[0][1] if finished else []

    def text(self, out):
        s = self.spec
        pieces = [self.pieces[t] for t in out if t not in (s["pad_id"], s["eos_id"]) and not
                  (self.pieces[t].startswith(">>") and self.pieces[t].endswith("<<"))]
        return self.tgt.decode_pieces(pieces)


def spm_cases(path, texts):
    import sentencepiece as spm
    sp = spm.SentencePieceProcessor(model_file=str(path))
    encode = [{"text": t, "pieces": sp.encode(t, out_type=str)} for t in texts]
    # decoding: the pieces of real sentences, and lists made to meet the edges of decode_pieces
    decode = []
    for t in texts:
        p = sp.encode(t, out_type=str)
        decode.append(p)
    byte = [sp.id_to_piece(i) for i in range(sp.get_piece_size()) if sp.is_byte(i)]
    crafted = [["▁"], ["▁", "▁a"], ["▁▁x", "y"], ["<unk>"], ["a", "<unk>", "b"], ["<s>", "▁Hi", "</s>"],
               ["▁Hello", "▁", "world"], ["not-a-piece-of-this-model", "▁x"], ["▁x", "▁not▁in▁model"], [],
               ["x", "▁"], ["▁", "▁", "x"]]
    if byte:
        crafted += [["▁a", "<0xE2>", "<0x9D>", "<0xA4>", "▁b"], ["<0xF0>", "<0x93>", "<0x80>", "<0x80>"],
                    ["<0xE2>", "x"], ["▁", "<0x41>"], ["<0xFF>", "<0xFE>"]]
    for pieces in crafted:
        decode.append(pieces)
    return {"sha256": sha(path), "encode": encode,
            "decode": [{"pieces": p, "text": sp.decode_pieces(p)} for p in decode]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.checkout.resolve() / "lib"))
    import getopusmt
    import opusmtpins
    dist = args.dist.resolve()
    getopusmt.path_of = lambda folder: str(dist / folder)
    every = [t for texts in SENTENCES.values() for t in texts]
    out = {"tool": "tools/opusmt_reference.py", "versions": {}, "spm": {}, "models": {}}
    import onnxruntime
    import sentencepiece
    out["versions"] = {"onnxruntime": onnxruntime.__version__, "sentencepiece": sentencepiece.__version__}
    for folder in sorted(opusmtpins.PINS):
        path = dist / folder
        model = {"files": {}, "directions": {}}
        for name in opusmtpins.FILES:
            pinned = opusmtpins.PINS[folder]["files"][name][0]
            if sha(path / name) != pinned:
                sys.exit("%s/%s is not the file Parseh pins" % (folder, name))
            model["files"][name] = pinned
        for name in ("source.spm", "target.spm"):
            digest = sha(path / name)
            if digest not in out["spm"]:
                print("spm", folder, name, file=sys.stderr)
                out["spm"][digest] = spm_cases(path / name, every)
            model[name] = digest
        for direction in opusmtpins.PINS[folder]["directions"]:
            spec = spec_of(getopusmt, folder, direction)
            ref = Reference(path, spec)
            src = direction.split("-")[0]
            cases = []
            for text in SENTENCES[src][:TRANSLATED] + [""]:
                ids, text_out = ref.translate(text)
                cases.append({"text": text, "input_ids": ref.encode(text) if text.strip() else [],
                              "ids": ids, "output": text_out})
                print(direction, repr(text), "->", repr(text_out), file=sys.stderr)
            model["directions"][direction] = {"spec": spec, "cases": cases}
        out["models"][folder] = model
    # The variants: one direction each, the first sentence of its language.
    variants = []
    for folder, direction in (("opus-mt-deu_eng_fra_por_spa-itc", "en-it"), ("opus-mt-tr-en", "tr-en"),
                              ("opus-mt-ira-deu_eng_fra_por_spa", "fa-en")):
        for v in VARIANTS:
            spec = dict(spec_of(getopusmt, folder, direction), **v)
            ref = Reference(dist / folder, spec)
            src = direction.split("-")[0]
            for text in (SENTENCES[src][0], REPEATS[src]):
                ids, text_out = ref.translate(text)
                variants.append({"model": folder, "spec": spec, "text": text, "ids": ids, "output": text_out})
                print(direction, v, "->", repr(text_out), file=sys.stderr)
    out["variants"] = variants
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
