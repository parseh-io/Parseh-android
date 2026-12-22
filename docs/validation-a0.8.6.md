# Android validation for a0.8.6

Build 11 brings the app up to Parseh a0.8.6, a release with one fix. **No device was driven for this build**, on an emulator or otherwise: the owner chose the host checks alone. The last build checked on devices is build 10 ([validation for a0.8.5](validation-a0.8.5.md)).

## The pin (build 11)

Build 11 pins the published Parseh a0.8.6:
- release commit `1eba13a8bf0485cf038a69134c5b66296830ad8d`;
- zip SHA-256 `3510371184e29868c41c0a5a81ff6c54be7eefbfb726fec423e41737ea64b4a3`, 27,039,909 bytes.

How it was taken:
- After publication, the zip and its `.sha256` were fetched from the release's assets with curl, signed out. The zip passed `sha256sum -c` and is byte for byte the zip Parseh's `lib/release.py build` made at the release commit.
- The same digest is in `parseh.lock`. The release check's build fetched the published zip and held it to the lock, and the payload inside the checked APK (`assets/parseh.zip`) has this digest.

Against a0.8.5 (`79b7910c`), Parseh's release commit changes only these:
- `lib/wordpack.py`, six lines: the pass of the Words builder that keeps the Persian analyzer's choices passes over a word whose sound the line made by a rule of its own. The app never runs the builder: a pack is assembled on a computer.
- `tests/test_words_line_ezafe.py`, the test of it, which is not in the zip.
- `VERSION`, the changelog, What's new and the three compiled guide files.

No page changed.

## What changed in the app

Between `android-a0.8.5-10` and `android-a0.8.6-11`:
- `app/build.gradle.kts`: the build number, 10 to 11;
- `parseh.lock`, and the pin's lines in `README.md` and `docs/releasing.md`;
- `tools/release-check.sh`: the `--host-only` switch used below;
- `docs/validation-a0.8.5.md`, build 10's own record.

The wheelhouse stayed at wheels-cp312-1.

## The release check (build 11): host checks only

`tools/release-check.sh --host-only android-a0.8.6-11` ran on 22 December 2026 on the tagged commit `e27548834f363da59bcbbcac2c83811d6cbb3f27`. The times are this machine's clock, which ran one hour behind GitHub's that day.

```
2026-12-22T08:55:32Z Release check of android-a0.8.6-11 at e27548834f363da59bcbbcac2c83811d6cbb3f27
2026-12-22T08:55:32Z Building release, debug and share-sender APKs
2026-12-22T08:56:16Z Unsigned release APK 9b26461d5964dd1c46dae2fc1b271634f4068f7a4966f8f5e5b14f3cd35f41e6
2026-12-22T08:56:16Z PASS: unit tests
2026-12-22T08:56:54Z PASS: translator against the reference
2026-12-22T08:56:54Z PASS: interrupted private-tree update
2026-12-22T08:56:54Z PASS: payload matches release checksum
2026-12-22T08:56:54Z PASS: 16 KB zip alignment
2026-12-22T08:56:54Z PASS: 16 KB ELF alignment
2026-12-22T08:56:54Z PASS: release identity
2026-12-22T08:57:02Z PASS: host checks of android-a0.8.6-11; the device cells were NOT run (--host-only). Unsigned SHA-256 9b26461d5964dd1c46dae2fc1b271634f4068f7a4966f8f5e5b14f3cd35f41e6
```

`record.json`: result `pass`, `device_cells` `not run`, commit `e27548834f363da59bcbbcac2c83811d6cbb3f27`, payload `35103711…b4a3`, unsigned SHA-256 `9b26461d5964dd1c46dae2fc1b271634f4068f7a4966f8f5e5b14f3cd35f41e6`, debug SHA-256 `553da9d50674351c4298f34bce32a6da3be46f36f80371d9e7bc042c06cefd8f`.

## Not checked

- The four device cells (phone and tablet, upright and sideways): not run for build 11. Build 10 passed them on 21 December 2026 with the same app code.
- The first start of the app on the a0.8.6 payload, and its update in place from build 10, on any device. The owner's own phone check before publishing is the first.
