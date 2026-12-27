# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import payload


VERSION = "a0.7.1"
PREFIX = "parseh-" + VERSION + "/"
FILENAME = "parseh-" + VERSION + ".zip"
URL = "https://github.com/parseh-io/Parseh/releases/download/" + VERSION + "/" + FILENAME


def release_zip(version=VERSION, manifest_version=VERSION):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(PREFIX + "VERSION", version + "\n")
        z.writestr(PREFIX + ".parseh-release.json", json.dumps({"version": manifest_version}))
    return archive.getvalue()


class PayloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # tools/release-check.sh sets a kept-archives folder for the whole check: a test's made-up zip is never put
        # there, nor taken from there in place of the download the test is about.
        kept = patch.dict(os.environ)
        kept.start()
        self.addCleanup(kept.stop)
        os.environ.pop("PARSEH_PAYLOAD_CACHE", None)
        self.root = Path(folder.name)
        self.output = self.root / "assets" / "parseh.zip"
        self.lock = self.root / "parseh.lock"
        self.archive = release_zip()
        self.digest = hashlib.sha256(self.archive).hexdigest()
        self.write_lock(self.digest)

    def write_lock(self, digest):
        self.lock.write_text(json.dumps({"version": VERSION, "url": URL, "sha256": digest}))

    def stage_download(self, archive, checksum):
        responses = {URL: archive, URL + ".sha256": checksum.encode("ascii")}
        with patch.object(payload, "urlopen", side_effect=lambda url, timeout: io.BytesIO(responses[url])):
            payload.prepare("release", None, self.output, self.lock)

    def test_a_kept_copy_of_the_pinned_archive_needs_no_download(self):
        cache = self.root / "payloads"
        cache.mkdir()
        (cache / FILENAME).write_bytes(self.archive)
        with patch.dict(os.environ, {"PARSEH_PAYLOAD_CACHE": str(cache)}), \
                patch.object(payload, "urlopen", side_effect=AssertionError("downloaded")):
            payload.prepare("release", None, self.output, self.lock)
        self.assertTrue(self.output.is_file())

    def test_a_kept_copy_that_differs_from_the_pin_is_not_used(self):
        cache = self.root / "payloads"
        cache.mkdir()
        (cache / FILENAME).write_bytes(b"something else")
        with patch.dict(os.environ, {"PARSEH_PAYLOAD_CACHE": str(cache)}):
            self.stage_download(self.archive, f"{self.digest}  {FILENAME}\n")
        # The download replaces the wrong copy with the pinned bytes, for the next run.
        self.assertEqual(hashlib.sha256((cache / FILENAME).read_bytes()).hexdigest(), self.digest)

    def test_local_archive_only_for_development(self):
        archive = self.root / FILENAME
        archive.write_bytes(self.archive)
        self.lock.write_text(json.dumps({"version": "a0.7.0"}))
        def stage(variant="debug", path=archive, digest=self.digest, checkout=None):
            return payload.prepare(variant, checkout, self.output, self.lock, archive=path, sha256=digest)
        with patch.object(payload, "urlopen") as network:
            self.assertEqual(stage(), VERSION)
            for args in [("release",), ("debug", archive, "0" * 64), ("debug", None),
                         ("debug", archive, None), ("debug", archive, self.digest, self.root)]:
                with self.subTest(args=args), self.assertRaises(ValueError):
                    stage(*args)
            network.assert_not_called()
        self.assertEqual(self.output.read_bytes(), self.archive)

    def test_local_archive_may_be_a_rehearsal_of_its_version(self):
        # Parseh's builder names a rehearsal's zip by its tag, parseh-a0.7.1-rc1.zip: its folder and its manifest
        # say a0.7.1-rc1, while VERSION already says a0.7.1. The payload is staged as it is, for the version a0.7.1.
        rehearsal = io.BytesIO()
        with zipfile.ZipFile(rehearsal, "w") as z:
            z.writestr("parseh-a0.7.1-rc1/VERSION", "a0.7.1\n")
            z.writestr("parseh-a0.7.1-rc1/.parseh-release.json", json.dumps({"version": "a0.7.1-rc1"}))
        rehearsal = rehearsal.getvalue()
        archive = self.root / "parseh-a0.7.1-rc1.zip"
        archive.write_bytes(rehearsal)
        digest = hashlib.sha256(rehearsal).hexdigest()
        self.lock.write_text(json.dumps({"version": "a0.7.0"}))
        with patch.object(payload, "urlopen") as network:
            self.assertEqual(payload.prepare("debug", None, self.output, self.lock, archive=archive, sha256=digest),
                             VERSION)
            for name in ["parseh-a0.7.1-rc0.zip", "parseh-a0.7.1-rc01.zip", "parseh-a0.7.1-RC1.zip",
                         "parseh-a0.7.1-beta.zip", "parseh-a0.7.1-rc2.zip"]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    renamed = self.root / name
                    renamed.write_bytes(rehearsal)
                    payload.prepare("debug", None, self.output, self.lock, archive=renamed, sha256=digest)
            network.assert_not_called()
        self.assertEqual(self.output.read_bytes(), rehearsal)

    def test_download_preserves_the_exact_verified_zip(self):
        self.stage_download(self.archive, f"{self.digest}  {FILENAME}\n")
        self.assertEqual(self.output.read_bytes(), self.archive)

    def test_failed_verification_keeps_previous_asset(self):
        self.output.parent.mkdir()
        self.output.write_bytes(b"asset from previous build")
        for archive, sum_text, error in [
            (self.archive, f"{'0' * 64}  {FILENAME}", "Published checksum"),
            (self.archive, f"{self.digest}  other.zip", "filename"),
            (self.archive + b"altered in transit", f"{self.digest}  {FILENAME}", "Downloaded Parseh zip"),
        ]:
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    self.stage_download(archive, sum_text)
                self.assertEqual(self.output.read_bytes(), b"asset from previous build")

    def test_verified_zip_must_identify_the_locked_version_twice(self):
        for archive in [release_zip(version="a0.7.0"), release_zip(manifest_version="a0.7.0")]:
            with self.subTest(archive_digest=hashlib.sha256(archive).hexdigest()):
                digest = hashlib.sha256(archive).hexdigest()
                self.write_lock(digest)
                with self.assertRaisesRegex(ValueError, "disagrees with parseh.lock"):
                    self.stage_download(archive, f"{digest}  {FILENAME}")
                self.assertFalse(self.output.exists())

    def test_unpublished_release_and_local_release_setting_refused_before_network(self):
        self.write_lock(None)
        with patch.object(payload, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "published upstream SHA-256"):
                payload.prepare("release", None, self.output, self.lock)
            with self.assertRaisesRegex(ValueError, "refuses a local"):
                payload.prepare("release", self.root, self.output, self.lock)
            network.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_output_may_not_overwrite_upstream_even_through_a_symlink(self):
        source = self.root / "upstream"
        source.mkdir()
        original = source / "important.py"
        original.write_text("existing code")
        alias = self.root / "alias-to-upstream"
        alias.symlink_to(source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "outside the Parseh checkout"):
            payload.prepare("debug", source, alias / original.name, self.lock)
        self.assertEqual(original.read_text(), "existing code")

    def test_local_edits_reach_upstream_builder_without_changing_the_checkout(self):
        source = self.root / "upstream"
        source.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", source, *args],
                                           env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))

        def snapshot():
            return (git("rev-parse", "HEAD"), git("diff", "--cached", "--binary"),
                    git("diff", "--binary"), git("status", "--porcelain", "--untracked-files=all"))

        git("init", "--quiet")
        (source / "lib").mkdir()
        # The fixture builder records the files in its input commit. Upstream owns
        # the actual release builder and its file selection.
        (source / "lib" / "release.py").write_text(
            "import json, pathlib, subprocess, sys, zipfile\n"
            "out = pathlib.Path(sys.argv[sys.argv.index('--out') + 1])\n"
            "out.mkdir()\n"
            "with zipfile.ZipFile(out / 'parseh-a0.7.1.zip', 'w') as z:\n"
            "    z.writestr('parseh-a0.7.1/VERSION', 'a0.7.1')\n"
            "    z.writestr('parseh-a0.7.1/.parseh-release.json', json.dumps({'version': 'a0.7.1'}))\n"
            "    for name in subprocess.check_output(['git', 'ls-tree', '--name-only', '-r', 'HEAD']).splitlines():\n"
            "        z.writestr('parseh-a0.7.1/' + name.decode(),\n"
            "                   subprocess.check_output(['git', 'show', b'HEAD:' + name]))\n"
        )
        (source / "page.js").write_text("original")
        (source / "VERSION").write_text(VERSION + "\n")
        git("add", "lib/release.py", "page.js", "VERSION")
        git("-c", "user.name=Test", "-c", "user.email=test@localhost",
            "-c", "commit.gpgsign=false", "commit", "-qm", "original")
        (source / "page.js").write_text("unstaged edit")
        (source / "picture.png").write_bytes(b"staged\x00bytes")
        git("add", "picture.png")
        (source / "private-data").write_text("untracked")
        before = snapshot()

        payload.prepare("debug", source, self.output, self.lock)

        self.assertEqual(snapshot(), before)
        self.assertEqual((source / "private-data").read_text(), "untracked")
        with zipfile.ZipFile(self.output) as z:
            self.assertEqual(z.read(PREFIX + "page.js"), b"unstaged edit")
            self.assertEqual(z.read(PREFIX + "picture.png"), b"staged\x00bytes")
            self.assertNotIn(PREFIX + "private-data", z.namelist())

    def test_development_checkout_may_run_ahead_of_the_pinned_release(self):
        source = self.root / "ahead"
        (source / "lib").mkdir(parents=True)
        subprocess.check_call(["git", "-C", source, "init", "--quiet"])
        (source / "VERSION").write_text("a0.7.2\n")
        (source / "lib" / "release.py").write_text(
            "import json, pathlib, sys, zipfile\n"
            "out = pathlib.Path(sys.argv[sys.argv.index('--out') + 1])\n"
            "out.mkdir()\n"
            "with zipfile.ZipFile(out / 'parseh-a0.7.2.zip', 'w') as z:\n"
            "    z.writestr('parseh-a0.7.2/VERSION', 'a0.7.2')\n"
            "    z.writestr('parseh-a0.7.2/.parseh-release.json', json.dumps({'version': 'a0.7.2'}))\n")
        subprocess.check_call(["git", "-C", source, "add", "."])
        subprocess.check_call(["git", "-C", source, "-c", "user.name=Test", "-c", "user.email=test@localhost",
                               "-c", "commit.gpgsign=false", "commit", "-qm", "ahead"])
        self.assertEqual(payload.prepare("debug", source, self.output, self.lock), "a0.7.2")
        with zipfile.ZipFile(self.output) as z:
            self.assertEqual(z.read("parseh-a0.7.2/VERSION"), b"a0.7.2")


if __name__ == "__main__":
    unittest.main()
