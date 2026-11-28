#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check ELF PT_LOAD alignment in the APK, including Chaquopy's Python extensions."""
import argparse
import io
from pathlib import Path
import struct
import zipfile


def alignments(f):
    header = f.read(64)
    if not header.startswith(b"\x7fELF"):
        return []
    if header[4:6] != b"\x02\x01":
        raise ValueError("The APK contains an unexpected non-64-bit or big-endian ELF")
    offset, = struct.unpack_from("<Q", header, 32)
    size, count = struct.unpack_from("<HH", header, 54)
    loads = []
    for i in range(count):
        f.seek(offset + size * i)
        kind, flags, file_offset, address, physical, file_size, mem_size, alignment = struct.unpack("<II6Q", f.read(56))
        if kind == 1:
            loads.append(alignment if (address - file_offset) % 16384 == 0 else 0)
    return loads


def inspect(archive, prefix=""):
    for name in archive.namelist():
        if name.startswith("assets/chaquopy/") and name.endswith(".imy"):
            with zipfile.ZipFile(io.BytesIO(archive.read(name))) as packed:
                yield from inspect(packed, name + "/")
        elif ".so" in Path(name).name:
            with archive.open(name) as f:
                loads = alignments(f)
            if loads:
                yield prefix + name, min(loads)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    args = parser.parse_args()
    with zipfile.ZipFile(args.apk) as package:
        libraries = dict(inspect(package))
    failed = [n for n in libraries if libraries[n] < 16384]
    for path in failed:
        print(f"{libraries[path]:5}  {path}")
    print(f"Checked {len(libraries)} ELF libraries. {len(failed)} require a rebuild for 16 KiB pages.")
    raise SystemExit(1 if failed or not libraries else 0)
