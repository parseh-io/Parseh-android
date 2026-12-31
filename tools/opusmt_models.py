#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The converted OPUS-MT models the translator's reference tests read, from where they are published.

    python3 tools/opusmt_models.py FOLDER [--checkout ../Parseh] [MODEL ...]

They are the files the app itself gets on Settings → Reading help: huggingface.co/parseh/<model>, at the revision and
with the SHA-256 that Parseh's lib/opusmtpins.py pins. Without names, all of them (about 5.6 GB). A file that is there
and right is left alone, so the command, asked again, goes on from where it was. Then name the folder to the checks:
export PARSEH_OPUSMT_DIST=FOLDER, or give it the name they look for, ../Parseh-translator-models/dist.
"""
import argparse
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("models", nargs="*", metavar="MODEL")
    ap.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[2] / "Parseh")
    a = ap.parse_args()
    if not (a.checkout / "lib/opusmtpins.py").is_file():
        ap.error(f"no Parseh checkout at {a.checkout} (name it with --checkout)")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(a.checkout.resolve() / "lib"))
    import download
    import getopusmt
    import opusmtpins

    unknown = sorted(set(a.models) - set(opusmtpins.PINS))
    if unknown:
        ap.error(f"Parseh pins no model named {', '.join(unknown)}")
    for model in a.models or sorted(opusmtpins.PINS):
        pin = opusmtpins.PINS[model]
        (a.folder / model).mkdir(parents=True, exist_ok=True)
        for name in opusmtpins.FILES:
            digest, size = pin["files"][name]
            file = a.folder / model / name
            if file.is_file() and file.stat().st_size == size and download.digest(str(file)) == digest:
                continue
            print(f"{model}/{name}, {size / 1e6:.1f} MB", flush=True)
            download.fetch(getopusmt.URL % (model, pin["revision"], name), str(file), sha256=digest, size=size, timeout=180)
        print(f"{model}: here", flush=True)
    print(f"export PARSEH_OPUSMT_DIST={a.folder.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
