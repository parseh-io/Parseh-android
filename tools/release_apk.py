#!/usr/bin/env python3
"""Verify a tagged Android release before and after owner signing."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def sdk(tool, *args):
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    executable = Path(home, "build-tools", "37.0.0", tool) if home else tool
    return subprocess.check_output([str(executable), *map(str, args)], text=True)


def check_unsigned(apk, tag):
    lock = json.loads((ROOT / "parseh.lock").read_text())
    check_identity(apk, tag, lock["version"], lock["sha256"])


def check_identity(apk, tag, upstream, sha256):
    match = re.fullmatch("android-" + re.escape(upstream) + r"-([1-9][0-9]*)", tag)
    if not match:
        raise ValueError("The tag must match the Parseh lock and Android build number.")
    version = match[1]
    identity = f"package: name='io.parseh.app' versionCode='{version}' versionName='{upstream} ({version})'"
    manifest = sdk("aapt", "dump", "badging", apk).splitlines()
    if not manifest[0].startswith(identity + " ") or "application-debuggable" in manifest:
        raise ValueError("The candidate must carry the tagged release identity and build type.")
    sdk("zipalign", "-c", "-P", "16", "4", apk)
    with zipfile.ZipFile(apk) as archive, archive.open("assets/parseh.zip") as payload:
        if digest(payload) != sha256:
            raise ValueError("The APK contains a different Parseh payload.")


def verify_signed(unsigned, signed, expected_cert=None):
    sdk("zipalign", "-c", "-P", "16", "4", signed)
    info = sdk("apksigner", "verify", "--min-sdk-version", "26", "--verbose", "--print-certs", signed)
    certs = set(re.findall(r"^(?:V[0-9.]+ Signer:|Signer #\d+) certificate SHA-256 digest: ([a-fA-F0-9]{64})$", info, re.M))
    if (len(certs) != 1 or "Number of signers: 1" not in info.splitlines()
            or "CN=Android Debug" in info or "Verified using v2 scheme (APK Signature Scheme v2): true" not in info):
        raise ValueError("Use the owner's single release certificate and enable APK Signature Scheme v2.")
    fingerprint = certs.pop().lower()
    if expected_cert is not None and expected_cert.lower().replace(":", "") != fingerprint:
        raise ValueError("The signed APK does not match the registered owner certificate.")
    with zipfile.ZipFile(unsigned) as original, zipfile.ZipFile(signed) as candidate:
        names = original.namelist()
        if names != candidate.namelist() or len(set(names)) != len(names):
            raise ValueError("Signing changed the APK entries. Use the documented v2 signing command.")
        layout = ("compress_type", "compress_size", "file_size", "CRC", "flag_bits", "external_attr")
        for name in names:
            before = original.getinfo(name)
            after = candidate.getinfo(name)
            # The signer may move offsets to align entries. Android also relies
            # on their storage method, particularly for uncompressed native code.
            if any(getattr(before, field) != getattr(after, field) for field in layout):
                raise ValueError(f"Signing changed the ZIP layout of {name}.")
            with original.open(name) as left, candidate.open(name) as right:
                if digest(left) != digest(right):
                    raise ValueError(f"Signing changed {name}.")
    return fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("unsigned", type=Path)
    parser.add_argument("--signed", type=Path)
    parser.add_argument("--cert", help="Registered public SHA-256 certificate fingerprint")
    args = parser.parse_args()
    check_unsigned(args.unsigned, args.tag)
    if args.signed:
        print(verify_signed(args.unsigned, args.signed, args.cert))


if __name__ == "__main__":
    main()
