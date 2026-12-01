# SPDX-License-Identifier: GPL-3.0-or-later
"""A long Persian book from Parseh's mini-fa fixture: its chapter copied N times, numbered apart, packed as a
book bundle the device's add page takes.  python3 long_persian_book.py <Parseh checkout> <out dir> <chapters>"""
import json, re, shutil, sys
from pathlib import Path
repo, out, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
for folder in ("markdown/exlex", "markdown/app", "youtube/lib", "lib", "tests", "."):
    sys.path.insert(0, str(repo / folder))
fa = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
src = repo / "tests/fixtures/books/persian/mini-fa"
d = out / "work/books/persian/long-fa"
shutil.rmtree(out / "work", ignore_errors=True)
shutil.copytree(src, d, ignore=shutil.ignore_patterns("reader", "main.pdf", "*.aux", "*.log"))
ch = (src / "ch1.tex").read_text(encoding="utf-8")
inputs = []
for i in range(1, n + 1):
    k = str(i).translate(fa)
    text = ch.replace("\\chapopen{۱}", "\\chapopen{%s}" % k)
    text = re.sub(r"\{۱\.", "{%s." % k, text)
    (d / ("ch%d.tex" % i)).write_text(text, encoding="utf-8")
    inputs.append("\\input{ch%d.tex}" % i)
main = (src / "main.tex").read_text(encoding="utf-8").replace("\\input{ch1.tex}", "\n".join(inputs))
(d / "main.tex").write_text(main, encoding="utf-8")
meta = json.loads((d / "book.json").read_text(encoding="utf-8"))
meta.update(slug="long-fa", title_latin="Long Farsi", title_en="A long Persian test book")
(d / "book.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
import drafts
(out / "work/config").mkdir(parents=True, exist_ok=True)
drafts.STORE = str(out / "work/config/drafts.json")
import bundle
bundle.pack_book(str(d), "text", to=str(out / "long-fa.zip"))
print(out / "long-fa.zip", sum(p.stat().st_size for p in d.glob("*.tex")))
