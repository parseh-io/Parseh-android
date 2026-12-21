# Android validation for a0.8.5

Build 10 brings the app up to Parseh a0.8.5. The unpublished candidates were checked first. Their records are [rc1](validation-a0.8.5-rc1.md), [rc2](validation-a0.8.5-rc2.md) and [rc3](validation-a0.8.5-rc3.md). Every result here comes from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

## The pin (build 10)

Build 10 pins the published Parseh a0.8.5:
- release commit `79b7910cbc8f7707bfc97ab21e7743186e6f3467`;
- zip SHA-256 `331816e216b5234a3b5311b6d8ea4a6fb8060716f981daa9a1ed68776521cff8`, 27,039,096 bytes.

How it was taken:
- The zip and its `.sha256` were fetched from the release's assets with curl. The zip passed `sha256sum --check --strict` and holds `VERSION` a0.8.5.
- Its `.parseh-release.json` names the release commit and 1,430 files.
- The same digest is in `parseh.lock`. `tools/payload.py --variant release` verified the sidecar against the lock and staged the zip.

Parseh says that, against rc3 (`e0ecadde`), the release commit changes only these:
- the dated headings of the changelog and What's new;
- the three compiled guide files;
- two test files.

No page or lib file changed.

The build number in `app/build.gradle.kts` is 10, and the local tag is `android-a0.8.5-10`. The wheelhouse stayed at wheels-cp312-1.

## The release check (build 10)

`tools/release-check.sh android-a0.8.5-10` ran in full on 21 December 2026, from 13:57 UTC, on the tagged commit `2d214cc9363f6e4f77b0723e27c5a403dc094f06`. Its emulators were on ports 5564 and 5566 (`PARSEH_CHECK_PORTS`). It passed at 17:29:45 UTC after two `--retry` runs:

```
2026-12-21T17:29:45Z PASS: phone upright
2026-12-21T17:29:45Z PASS: release check of android-a0.8.5-10. Unsigned SHA-256 778a09b3a57597d8d1f5e7585b59700aae0e0c497f517772f223f4ead59eafad
```

`record.json`: result `pass`, commit `2d214cc9363f6e4f77b0723e27c5a403dc094f06`, payload `331816e2…cff8`, unsigned SHA-256 `778a09b3a57597d8d1f5e7585b59700aae0e0c497f517772f223f4ead59eafad`, debug SHA-256 `b6a15bf47ca32e4dda90feccce350aa7c040a512a9089e5f3a1e0febbe925c39`.

**Host checks**, all PASS on the first run:
- the unit tests;
- the translator against the reference;
- the interrupted private-tree update;
- the payload against the release checksum;
- 16 KB zip and ELF alignment;
- the release identity.

**Device cells:**

| Cell | First run | `--retry` 1 (15:45) | `--retry` 2 (16:38) |
|---|---|---|---|
| tablet upright | PASS, 14:51 | | |
| phone sideways | PASS, 14:52 | | |
| tablet sideways | red, 15:44 | PASS, 16:36 | |
| phone upright | red, 14:00 | red, 15:48 | PASS, 17:29 |

The final cells had 129–131 PASS lines each, no traceback, and one NOTE each: the KaamelDict mark, as in rc2's record. Each final cell ended with its PASS lines for these checks: words-list, words-cards, a085-pages, sync-device and launch-device.

**The reds**, neither one from Parseh:
- **phone upright, twice: adb lost the emulator during locked-sync.**
  - Both times this was `adb shell dumpsys power` exiting 255 while the screen was off during the first sync. The first run lost it at the screen-off itself (14:00:50). The first retry lost it 122 s into the locked transfer (15:48:50).
  - The emulator was not killed, and the other emulator lost nothing at those moments.
  - After the loss, every later suite in the cell refused: "Already installed: io.parseh.app".
  - Between build 9 and build 10, `app/` differs by the build number. `locked_sync.py` and the release check did not change, and phone sideways passed the same locked transfer.
  - So the coordinator took it for an emulator or adb fault and asked for one more retry. Before it, with no device attached, the adb server was restarted (`adb kill-server`). It then passed.
  - adb is 1.0.41 (37.0.1-15733141), and the emulator is 37.3.10.
- **tablet sideways, once: words-list's sync after the paused computer resumes.** It ran over 180 s ("Timed out waiting for a sync to its end", `words_list_device.py:277`). The same step passed in the three other cells and on the retry, and it was not looked into.

Earlier attempts' logs are in `build/release-check/android-a0.8.5-10/cells/attempt-1/` and `attempt-2/`.

## Not run

- Nothing was left out of the release check: all four cells ran their whole suites. Everything listed as not run in the [rc2](validation-a0.8.5-rc2.md) and [rc3](validation-a0.8.5-rc3.md) records that the release check does not cover is still not run. That includes the "sound from KaamelDict" mark in a look-up sheet, a sentence of your own crossing a sync, and the Arabic, Hindi, Chinese and Japanese lines.
- A real phone, signing and publishing are the owner's. Nothing was pushed, signed or published, and the tag `android-a0.8.5-10` is local.
