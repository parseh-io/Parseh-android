# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage one upstream archive for Android, without writing into the source checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile


LOCK = Path(__file__).resolve().parents[1] / "parseh.lock"


def release(lock, output):
    version = lock["version"]
    filename = f"parseh-{version}.zip"
    expected_url = f"https://github.com/parseh-io/Parseh/releases/download/{version}/{filename}"
    if lock["url"] != expected_url:
        raise ValueError("Expected the Parseh release workflow's archive URL in parseh.lock")
    digest = lock["sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("parseh.lock needs the published upstream SHA-256 for " + version)
    # A kept copy of the pinned archive (PARSEH_PAYLOAD_CACHE, set by tools/release-check.sh) is used when its bytes are
    # the pinned ones: a release's tests download nothing once the pin's archive is kept. GitHub's build sets no cache.
    cache = os.environ.get("PARSEH_PAYLOAD_CACHE")
    kept = Path(cache) / filename if cache else None
    if kept is not None and kept.is_file():
        with kept.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() == digest:
                shutil.copyfile(kept, output)
                return
    with urlopen(expected_url + ".sha256", timeout=45) as checksum:
        fields = checksum.read(1024).decode("ascii").split()
    if fields != [digest, filename]:
        raise ValueError("Published checksum or filename disagrees with parseh.lock")
    with urlopen(expected_url, timeout=90) as archive, output.open("wb") as dest:
        shutil.copyfileobj(archive, dest)
    with output.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("Downloaded Parseh zip disagrees with the pinned SHA-256")
    if kept is not None:
        kept.parent.mkdir(parents=True, exist_ok=True)
        partial = kept.with_name(kept.name + ".partial")
        shutil.copyfile(output, partial)
        partial.replace(kept)


def checkout_payload(checkout, temp, output, version):
    # lib/release.py selects the distributable files via the upstream export rules.
    # Apply tracked work in a disposable clone when the developer is trying a change.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", GIT_OPTIONAL_LOCKS="0")
    def git(tree, *args, **kwargs):
        return subprocess.run(["git", "-C", tree, *args], check=True, env=env, **kwargs)
    patch = git(checkout, "diff", "--binary", "--no-ext-diff", "HEAD", stdout=subprocess.PIPE).stdout
    source = checkout
    if patch:
        source = temp / "checkout"
        git(checkout, "clone", "--quiet", "--shared", "--", str(checkout), str(source))
        git(source, "apply", "--index", "--binary", "-", input=patch)
        git(source, "-c", "user.name=Android dev build", "-c", "user.email=dev@localhost",
            "-c", "commit.gpgsign=false", "commit", "-qm", "Temporary Android development snapshot")
    subprocess.run([sys.executable, "-B", str(source / "lib/release.py"), "build",
                    "--out", str(temp / "dist")], cwd=source, env=env, check=True)
    (temp / "dist" / f"parseh-{version}.zip").replace(output)


def prepare(variant, checkout, output, lockfile=LOCK, *, archive=None, sha256=None):
    lock = json.loads(lockfile.read_text())
    version = lock["version"]
    name = None
    if not re.fullmatch(r"a\d+\.\d+\.\d+", version):
        raise ValueError("Invalid Parseh release version")
    if variant == "release" and checkout is not None:
        raise ValueError("A release build refuses a local Parseh checkout")
    if archive is not None or sha256 is not None:
        if variant != "debug" or checkout is not None:
            raise ValueError("Local archives are for development only, without --checkout")
        if archive is None or not re.fullmatch(r"[0-9a-f]{64}", sha256 or ""):
            raise ValueError("Supply both --archive and --sha256")
        # A rehearsal's zip is named by its tag, as Parseh's builder names it: parseh-aX.Y.Z-rcN.zip, N from 1.
        match = re.fullmatch(r"parseh-((a\d+\.\d+\.\d+)(?:-rc[1-9]\d*)?)\.zip", archive.name)
        if not match:
            raise ValueError("Expected parseh-aX.Y.Z.zip or parseh-aX.Y.Z-rcN.zip")
        name, version = match[1], match[2]
    output = output.resolve()
    if checkout is not None:
        checkout = checkout.resolve(strict=True)
        if output.is_relative_to(checkout):
            raise ValueError("The payload destination must be outside the Parseh checkout")
        # Development may run ahead of the pinned release. The zip must then agree with the checkout itself.
        version = (checkout / "VERSION").read_text().strip()
        if not re.fullmatch(r"a\d+\.\d+\.\d+", version):
            raise ValueError("Invalid Parseh checkout version")
    name = name or version
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="parseh-stage-", dir=output.parent) as directory:
        temp = Path(directory)
        staged = temp / "payload.zip"
        if archive is not None:
            shutil.copyfile(archive, staged)
            with staged.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
                    raise ValueError("Local archive disagrees with --sha256")
        elif checkout is None:
            release(lock, staged)
        else:
            checkout_payload(checkout, temp, staged, version)
        with zipfile.ZipFile(staged) as z:
            prefix = f"parseh-{name}/"
            if prefix + "VERSION" not in z.namelist():
                raise ValueError(f"The zip has no {prefix}VERSION")
            if z.read(prefix + "VERSION").decode().strip() != version:
                raise ValueError("Embedded VERSION disagrees with parseh.lock")
            # VERSION says the version; the manifest says what was built, a rehearsal's tag included.
            if json.loads(z.read(prefix + ".parseh-release.json"))["version"] != name:
                raise ValueError("Embedded release manifest disagrees with parseh.lock")
        staged.replace(output)
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("debug", "release"), required=True)
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--archive", type=Path, help="development only: parseh-aX.Y.Z.zip or a rehearsal's parseh-aX.Y.Z-rcN.zip")
    parser.add_argument("--sha256", help="expected SHA-256 of --archive")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resources", type=Path, help="generate Android launcher resources from that archive")
    args = parser.parse_args()
    try:
        if args.checkout and args.resources and args.resources.resolve().is_relative_to(args.checkout.resolve()):
            raise ValueError("Generated resources must be outside the Parseh checkout")
        version = prepare(args.variant, args.checkout, args.output, archive=args.archive, sha256=args.sha256)
        if args.resources:
            with zipfile.ZipFile(args.output) as z:
                record, = [n for n in z.namelist() if n.count("/") == 1 and n.endswith("/.parseh-release.json")]
                for asset, dest in [("parseh-192.png", "mipmap-nodpi/parseh.png"),
                                    ("parseh-maskable-512.png", "drawable-nodpi/parseh_maskable.png")]:
                    icon = args.resources / dest
                    icon.parent.mkdir(parents=True, exist_ok=True)
                    icon.write_bytes(z.read(record.split("/")[0] + f"/lib/icons/{asset}"))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        sys.exit(f"Cannot prepare Parseh payload: {error}")
