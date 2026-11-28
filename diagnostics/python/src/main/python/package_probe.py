# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Parseh's own feature paths in a disposable private tree."""
import io
import json
import os
from pathlib import Path
import platform
import secrets
import ssl
import sys
import tempfile
import zipfile


def identity(root):
    import syncid
    key = str(root / "key.pem")
    cert = str(root / "cert.pem")
    syncid._mint_cryptography(key, cert, "android-probe")
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_cert_chain(cert, key)


def photo(root):
    from PIL import Image
    import store
    data = io.BytesIO()
    Image.new("RGB", (8, 6)).save(data, "JPEG")
    jpeg, ext = store.intake_image(data.getvalue())
    with Image.open(io.BytesIO(jpeg)) as im:
        im.load()
        assert ext == ".jpg" and im.size == (8, 6)


def heic(root):
    from PIL import Image
    import store
    # Single generated 8 x 6 frame. The decoder is required even if there is no encoder.
    jpeg, ext = store.intake_image(Path(__file__).with_name("photo.heic").read_bytes())
    with Image.open(io.BytesIO(jpeg)) as im:
        im.load()
        assert ext == ".jpg" and im.format == "JPEG" and im.size == (8, 6)


def pdf(root):
    import pymupdf
    import store
    path = root / "figure.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((30, 30), "Figure")
        doc.save(path)
    assert store.ensure_pdf_twin(path) and "<svg" in store.pdf_twin(path).read_text()


def chinese(root):
    import spacy_pkuseg  # also check that the native extension loads
    import pypinyin
    import segmenter
    import words
    if not segmenter.model_ready("zh", "spacy_ontonotes"):
        raise ValueError("Chinese word model is missing")
    sentence = "学习中文"
    pairs = words.propose(sentence, "zh")
    assert len(pairs) > 1 and "".join(word for word, reading in pairs) == sentence
    assert all(reading.strip() for word, reading in pairs), "missing pinyin for a Chinese word"


def run(archive, progress):
    outcomes = {}
    with tempfile.TemporaryDirectory(dir=Path(archive).parent) as tmp:
        progress.stage("unpack Parseh archive")
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        tree, = Path(tmp).glob("parseh-*")
        sys.path[:0] = [str(tree / path) for path in ("", "lib", "youtube/lib", "markdown/app", "markdown/exlex")]
        os.environ.update(PARSEH_APP="android", PARSEH_APP_KEY=secrets.token_hex(32),
                          PARSEH_APP_DEVICE="diagnostic")
        for name, check in [("server_import", lambda root: __import__("serve")), ("identity", identity),
                            ("jpeg", photo), ("heic", heic), ("pdf_svg", pdf), ("chinese", chinese)]:
            try:
                progress.stage(name)
                check(tree)
                outcomes[name] = "pass"
            except Exception as exc:
                outcomes[name] = f"{type(exc).__name__}: {exc}"
    return json.dumps(dict(abi=platform.machine(), python=platform.python_version(),
                           page_bytes=os.sysconf("SC_PAGE_SIZE"), features=outcomes,
                           all_passed=all(outcome == "pass" for outcome in outcomes.values())))
