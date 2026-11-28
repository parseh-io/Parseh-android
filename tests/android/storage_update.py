#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Android's installation/recovery code against the updater rules in the built APK."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app/src/main/python"))
import android_engine


def pack(path, upstream, version, files):
    """Make a small two-version fixture with the real shipped path/ownership rules."""
    entries = dict(files, **{"lib/updater.py": upstream})
    manifest = {
        "commit": sha256(version.encode()).hexdigest(),
        "version": version,
        "files": {p: {"size": len(b), "sha256": sha256(b).hexdigest(), "mode": "0644"}
                  for p, b in entries.items()},
    }
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(f"parseh-{version}/{name}", data)
        z.writestr(f"parseh-{version}/.parseh-release.json", json.dumps(manifest))


def check(apk):
    with zipfile.ZipFile(apk) as package, package.open("assets/parseh.zip") as payload, zipfile.ZipFile(payload) as z:
        script, = [n for n in z.namelist() if n.endswith("/lib/updater.py")]
        updater = z.read(script)
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        old, new = home / "old.zip", home / "new.zip"
        pack(old, updater, "a1.0.0", {"lib/a": b"old", "lib/retired": b"old", "lib/removed": b"old"})
        pack(new, updater, "a1.0.1", {"lib/a": b"new", "lib/b": b"program"})
        android_engine.install(old, home)
        root = home / "parseh"
        for rel, data in [("lib/retired", b"modified"), ("lib/b", b"my collision"), ("config/sync/id", b"identity"),
                          ("markdown/library/draft/source.md", b"only copy"), ("books/en/media.wav", b"recording")]:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        (home / "inbox").mkdir()
        (home / "inbox/pending.parseh-later.json").write_text("pending")
        replace = android_engine.replace_bytes
        def interrupted(path, data):
            if path == root / "lib/b":
                raise OSError("interrupted test installation")
            return replace(path, data)
        with patch.object(android_engine, "replace_bytes", side_effect=interrupted):
            try:
                android_engine.install(new, home)
            except OSError as e:
                assert str(e) == "interrupted test installation"
            else:
                raise AssertionError("interruption was never reached")
        assert json.loads((root / ".parseh-release.json").read_bytes())["version"] == "a1.0.0"
        android_engine.install(new, home)
        android_engine.install(new, home)
        assert (root / "lib/b").read_bytes() == b"program" and (root / "lib/a").read_bytes() == b"new"
        assert not (root / "lib/removed").exists() and not (root / "lib/retired").exists()
        recovered, = (home / "recovered").iterdir()
        assert (recovered / "lib/b").read_bytes() == b"my collision"
        assert (recovered / "lib/retired").read_bytes() == b"modified"
        assert (root / "config/sync/id").read_bytes() == b"identity"
        assert (root / "markdown/library/draft/source.md").read_bytes() == b"only copy"
        assert (root / "books/en/media.wav").read_bytes() == b"recording"
        assert (home / "inbox/pending.parseh-later.json").read_text() == "pending"
        print("PASS: interrupted upgrade replayed, shipped code replaced, edits, shelves, identity and inbox preserved")


if __name__ == "__main__":
    check(sys.argv[1])
