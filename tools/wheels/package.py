#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Package one tested, self-contained wheelhouse and write its download checksum."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package(directory, output):
    inputs = json.loads(Path(__file__).with_name("sources.json").read_text())
    members = []
    for entry in inputs:
        name = entry["path"]
        if name.startswith(("models/", "published/")):
            path = directory / name.removeprefix("published/")
            if sha256(path) != entry["sha256"]:
                raise ValueError(f"Checksum mismatch for {name}")
            members.append(path)

    builds = set()
    arches = {}
    required = {name.replace("-", "_") for name in
                Path(__file__).with_name("build-order.txt").read_text().splitlines()}
    for path in directory.glob("*.whl"):
        name = path.name.split("-", 1)[0]
        if name not in required:
            continue
        platform = path.stem.rsplit("-", 1)[1]
        arch = platform.split("_", 2)[-1] if platform.startswith("android_") else platform
        if (name, arch) in builds:
            raise ValueError(f"Multiple wheel builds for {name} ({arch})")
        builds.add((name, arch))
        arches.setdefault(name, set()).add(arch)
        members.append(path)
    for name in required:
        abis = arches.get(name, set())
        if abis != {"arm64_v8a", "x86_64"}:
            raise ValueError(f"Incomplete ABI set for {name}: {sorted(abis)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        partial = Path(temp.name)
    try:
        with zipfile.ZipFile(partial, "w") as archive:
            for path in sorted(members):
                entry = zipfile.ZipInfo(path.relative_to(directory).as_posix())
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, path.read_bytes())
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
    parser.add_argument("output_zip", type=Path)
    args = parser.parse_args()
    package(args.wheelhouse, args.output_zip)
