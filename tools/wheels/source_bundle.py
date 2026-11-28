#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Package sources, patches and notices for the pinned Android wheelhouse."""
import argparse
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import tarfile
import tempfile
import tomllib
import zipfile

from fetch import fetch
from package import sha256

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# Git LFS SHA-256 values from the MIT pipeline identified in docs/native-sources.md.
TOKENIZER = {
    "features.msgpack": "fd4322482a7018b9bce9216173ae9d2848efe6d310b468bbb4383fb55c874a18",
    "weights.npz": "5ada075eb25a854f71d6e6fa4e7d55e7be0ae049255b1f8f19d05c13b1b68c9e",
}


def rust_sources(crypto_archive):
    with tarfile.open(crypto_archive) as source:
        member = next(m for m in source if m.name.endswith("/src/rust/Cargo.lock"))
        lock = tomllib.loads(source.extractfile(member).read().decode())
    crates = []
    for package in lock["package"]:
        if "source" not in package:  # Part of the cryptography source tree.
            continue
        if package["source"] != "registry+https://github.com/rust-lang/crates.io-index":
            raise ValueError(f"Unrecognized Cargo source for {package['name']}")
        name = package["name"]
        filename = f"{name}-{package['version']}.crate"
        crates.append({"path": f"crates/{filename}", "sha256": package["checksum"],
                       "url": f"https://static.crates.io/crates/{name}/{filename}"})
    return crates


def confirm_inputs(entries, cache, download):
    def confirm(entry):
        if download:
            fetch(entry, cache)
        path = cache / entry["path"]
        if sha256(path) != entry["sha256"]:
            raise ValueError(f"Incorrect source digest: {path}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(confirm, entries))


def wheel_notices(wheels):
    notices = {}
    with zipfile.ZipFile(wheels) as archive:
        model = "models/spacy_ontonotes.zip"
        if {n for n in archive.namelist() if n.startswith("models/")} != {model}:
            raise ValueError("Unexpected packaged models")
        with zipfile.ZipFile(io.BytesIO(archive.read(model))) as tokenizer:
            hashes = {n: hashlib.sha256(tokenizer.read(n)).hexdigest() for n in tokenizer.namelist()}
            if hashes != TOKENIZER:
                raise ValueError("Tokenizer differs from the published MIT weights")
        for fullname in archive.namelist():
            if not fullname.endswith(".whl"):
                continue
            package = fullname.split("-")[0]
            with zipfile.ZipFile(io.BytesIO(archive.read(fullname))) as wheel:
                for name in wheel.namelist():
                    filename = Path(name).name.lower()
                    if not filename.startswith(("license", "licence", "copying", "copyright", "notice")):
                        continue
                    path = f"notices/wheels/{package}/{name}"
                    contents = wheel.read(name)
                    if path in notices and contents != notices[path]:
                        raise ValueError(f"Architecture-specific notice differs: {fullname}/{name}")
                    notices[path] = contents
    return notices


def make_bundle(wheels, cache, output, download):
    lock = json.loads((ROOT / "gradle/wheelhouse.lock").read_text())
    if sha256(wheels) != lock["sha256"]:
        raise ValueError("Wheelhouse differs from gradle/wheelhouse.lock")
    inputs = json.loads((HERE / "sources.json").read_text())
    entries = [e for e in inputs if "/packages/" in e["path"]]
    entries.extend(json.loads((HERE / "companion-inputs.json").read_text()))
    confirm_inputs(entries, cache, download)
    crypto = next(e for e in entries if Path(e["path"]).name.startswith("cryptography-"))
    crates = rust_sources(cache / crypto["path"])
    confirm_inputs(crates, cache, download)

    files = {f"inputs/{e['path']}": cache / e["path"] for e in entries + crates}
    guide = ROOT / "docs/native-sources.md"
    files["README.md"] = guide if guide.exists() else ROOT / "README.md"
    files["LICENSE"] = ROOT / "LICENSE"
    files["gradle/wheelhouse.lock"] = ROOT / "gradle/wheelhouse.lock"
    for path in HERE.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            files[path.relative_to(ROOT).as_posix()] = path
    files.update(wheel_notices(wheels))
    files["source-inputs.json"] = (json.dumps(entries + crates, indent=2) + "\n").encode()
    freetype = next(cache / e["path"] for e in entries if Path(e["path"]).name.startswith("freetype-"))
    with tarfile.open(freetype) as source:
        member = next(m for m in source if m.name.endswith("/docs/FTL.TXT"))
        files["notices/FreeType/FTL.TXT"] = source.extractfile(member).read()

    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        partial = Path(temp.name)
    try:
        with zipfile.ZipFile(partial, "w") as result:
            for name, content in sorted(files.items()):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                executable = isinstance(content, Path) and (content.stat().st_mode & 0o111)
                info.external_attr = (0o100755 if executable else 0o100644) << 16
                with result.open(info, "w") as dest:
                    if isinstance(content, bytes):
                        dest.write(content)
                    else:
                        with content.open("rb") as source:
                            shutil.copyfileobj(source, dest, length=1024 * 1024)
        partial.chmod(0o644)
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)
    line = f"{sha256(output)}  {output.name}\n"
    output.with_name(output.name + ".sha256").write_text(line)
    print(line, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--download", action="store_true", help="fetch missing or damaged inputs")
    args = parser.parse_args()
    make_bundle(args.wheelhouse, args.cache, args.output, args.download)
