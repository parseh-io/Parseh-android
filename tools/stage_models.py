# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage the verified model zips built alongside the Android wheels."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime"))
from android_models import MODELS

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--assets", required=True, type=Path)
    args = parser.parse_args()
    dest = args.assets / "models"
    expected = {name + ".zip" for name in MODELS} if args.wheelhouse else set()
    for previous in dest.glob("*.zip"):
        if previous.name not in expected:
            previous.unlink()
    if args.wheelhouse:
        dest.mkdir(parents=True, exist_ok=True)
        for name, want in MODELS.items():
            path = args.wheelhouse / "models" / (name + ".zip")
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != want:
                    sys.exit("Chinese model checksum mismatch: " + path.name)
            shutil.copyfile(path, dest / path.name)
