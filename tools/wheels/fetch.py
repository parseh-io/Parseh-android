#!/usr/bin/env python3
"""Fetch immutable source inputs for the Android wheels and Chinese models."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import urllib.request


def source_url(entry):
    url = entry["url"]
    if not url.startswith("pypi:"):
        return url
    project, version = url.removeprefix("pypi:").split("==")
    with urllib.request.urlopen(f"https://pypi.org/pypi/{project}/{version}/json", timeout=45) as response:
        files = json.load(response)["urls"]
    return next(f["url"] for f in files
                if f["packagetype"] == "sdist" and f["digests"]["sha256"] == entry["sha256"])


def fetch(entry, root):
    target = root / entry["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as existing:
            if hashlib.file_digest(existing, "sha256").hexdigest() == entry["sha256"]:
                return
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
        partial = Path(out.name)
        try:
            digest = hashlib.sha256()
            with urllib.request.urlopen(source_url(entry), timeout=120) as response:
                while chunk := response.read(1024 * 1024):
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != entry["sha256"]:
                raise ValueError(f"Checksum mismatch for {target.name}")
            out.flush()
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    entries = json.loads(Path(__file__).with_name("sources.json").read_text())
    for entry in entries:
        fetch(entry, root)
