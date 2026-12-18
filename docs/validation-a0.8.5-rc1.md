# Android validation for a0.8.5-rc1 (a candidate for the owner's own use)

The owner asked to have a0.8.5 on his device this weekend, before a0.8.5 is released: "produce the zip and apk without releasing to GitHub". So this is a provisional candidate. Nothing is pushed, no tag is pushed, and nothing is published. Build 10 for release comes next week, from the published a0.8.5 (see [Next week](#next-week-build-10)). All the checks below ran on Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not on a phone. They ran on 18 December 2026, under the owner's lighter rule for this release:
- only the checks a0.8.5's changes reach;
- a red is rerun alone once;
- a red not caused by a0.8.5 is written down and left.

## The candidate

Parseh built `parseh-a0.8.5-rc1.zip` with `lib/release.py build --tag a0.8.5-rc1` at commit `1140dd43da6e0b42152c77b4078303d7d363e632` (branch `a085-int`, not pushed). Its details:
- 1,416 files, in 26,423,004 bytes;
- SHA-256 `549d90ff59284faad5d75dfc67ade7aa4098d8305105b7ff87cb0ef1f2ce77a7`;
- its manifest says `a0.8.5-rc1`, and its `VERSION` says `a0.8.5`.

Its `data_formats` are the same as a0.8.4's, entry for entry.

On the branch `a085-app` (local), the build number in `app/build.gradle.kts` is 10, and `parseh.lock` still names a0.8.4. The zip went in as for a0.8.4's rehearsal, through `-PparsehArchive`/`-PparsehSha256` and the `provisional` build type. That build type is the release configuration, unsigned and not debuggable. `tools/release-check.sh --provisional` built it from a disposable clone of `51e2e6d`. The clone carried a local tag `android-a0.8.5-10`, which existed only there and was deleted with it.

| Item | Result |
|---|---|
| Unsigned provisional APK | `a0.8.5 (10)`, versionCode 10, 261,790,357 bytes, SHA-256 `8e9e3df5b5ec11dd0c0257aff82f51c6907a811122027fe089b7f56ac1d29fb0` |
| Where it is | `build/candidates/a0.8.5-rc1/parseh-android-a0.8.5-rc1-10-unsigned.apk`, with its `.sha256`; the logs are in `logs/` beside it |
| Debug APK (the device checks) | 262,883,972 bytes, SHA-256 `2234418081169722978b9206182030d0f4574469d1c27d5cfa63304fc80e635a` |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against rc1's checksum, 16 KB zip alignment, 16 KB ELF alignment, provisional identity: pass |

Every device check below ran on these same two APKs. The mends after the first run were to the checks only, and the APK was not rebuilt. So the APK the owner signs is the one that was checked.

## Putting it on the owner's device

1. **Sign it with the Parseh key**, as build 9 was (`docs/releasing.md`, "Sign and publish the APK"). `tools/sign-candidate.sh` signs only a GitHub draft with a passing `record.json`, so it refuses this candidate. The owner runs the `apksigner` command the script runs, with the same flags:

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android && source tools/android-env.sh
   D=build/candidates/a0.8.5-rc1
   "$ANDROID_HOME/build-tools/37.0.0/apksigner" sign --ks /home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12 --ks-key-alias parseh --v1-signing-enabled false --v2-signing-enabled true --v4-signing-enabled false --out $D/parseh-android-a0.8.5-rc1-10.apk $D/parseh-android-a0.8.5-rc1-10-unsigned.apk
   "$ANDROID_HOME/build-tools/37.0.0/apksigner" verify --print-certs $D/parseh-android-a0.8.5-rc1-10.apk
   ```

   The certificate's SHA-256 must be `9b16e634e9bf3feb7ad38f01bc8ff3d8e7c276463144a5d10b1a92222786f140`, which is build 9's signer.
2. **Install it over build 9.** Use `adb install -r` on the signed file, or open the file on the device and choose Update. Do not uninstall build 9 first: uninstalling deletes the app's data. A Parseh backup (Settings → Backups) first is cheap insurance.

**Data.** The candidate installs over build 9 and keeps the data: the same package and the same key, with a higher versionCode (10 > 9). On its first start the app sees a new install time and updates its private tree in place, keeping the person's files. The host check "interrupted private-tree update" covers that update. Three things stop it:
- another key: Android refuses with "App not installed" (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`);
- uninstalling first;
- an install over a debug build.

a0.8.5 raises `PACK_RULES` to 5, so the Words packs made by a0.8.4 show as behind. They stay behind until a computer on a0.8.5 builds them again and the device syncs.

**Next week.** Build 10 for release has the same versionCode, 10. It installs over this candidate, because Android refuses only a lower versionCode. An equal one with the same key is an update, and the tree is refreshed because the install time changes.

## The device checks

### First run: `tools/release-check.sh --provisional`, 15:44–17:10 UTC, ports 5564 and 5566

Every cell failed. Everything outside the Words checks passed, with three exceptions, each in one cell:
- **Phone upright.** It ran nothing: the release smoke test's `adb install` failed when adb lost the emulator (15:49:55 UTC).
- **Phone sideways, locked sync.** It stopped when adb lost the emulator (`dumpsys power` exit 255, 15:59:27 UTC).
- **Tablet upright, platform.** It timed out waiting for "return from reader". This did not recur in the second run.
- **Tablet sideways, locked sync.** "Failed to fetch" after the individual fetch. This recurred in the second run and was explained (below).

The Words checks failed in three cells, in the same places. They were the app's own checks expecting a0.8.4:
- **The Words bar's titles.** a0.8.5's `lib/appbar.js` names a word's page by its word (`forno`) and studying "Study", where a0.8.4 said "Words · Italian". words-device, words-readings and words-after asserted the old title. They now want the new ones.
- **New words drawn at random.** a0.8.5 draws the next new word at random, with a commoner word likelier. It drew میان before داخل for the picture card, and `riva` before `forno`. Parseh's own suites since a0.8.5 do the same as the mend: the other new words are put in as met, due far ahead, so the word the check asks about is the only new one. This was done in words-cards, words-device and words-readings.

### What a0.8.5 adds to the app: [pages-a085](../tests/android/pages_a085_device.py) (new, `--only a085-pages`, in every cell)

The fixtures are Parseh's own:
- `tests/words_translit_harness.py`: the Persian pair, with its sentence «با این کار احساس می‌کنم کنارت هستم.»;
- `tests/vocab_harness.py`: the books and the videos.

Everything was touched for real, and back is Android's own BACK key. Results from every cell:

- **The Words bar.** The pair's page says "Words · Persian" and Your words says "Your words", each with ← and ⌂. Studying says "Study". Your words' ←, touched, goes to the pair.
- **Written | Spoken.** Touched, it turns the line from `bā in kār ___ mi-konam kenārat hastam.` to `… kenāret hastam.`. Spoken is kept across a reload.
- **The readings sheet.** A touch on the marked word opens «kenārat — Said kenāret, in everyday speech in Tehran … Also read konārat», inside the screen and above the gesture bar:

  | Form | Gesture bar from | The sheet ends at |
  |---|---:|---:|
  | Phone upright | 891 | 612 |
  | Phone sideways | 388 | 361 |
  | Tablet upright | 1,248 | 520 |
  | Tablet sideways | 768 | 523 |
- **The ⚙ Vocabulary door.** In a book's reader (`/books/persian/multi-fa/reader/`) and a video's player (`/youtube/v/persian-words-b2c3d4/`), «Vocabulary» is the first thing in the panel's first theme (Levels & reading, Watching & reading). Touched, the list comes up as a sheet with 4 and 5 words. Its last word ends above the gesture bar: 848 against 891 on the phone upright, 345 against 388 sideways, 1,205 against 1,248 on the tablet upright, and 725 against 768 sideways. A touched word takes the sheet down and lights its place. The gear has no Interface group.
- **Android's back: Parseh's fault, red in every cell.** Back leaves the page instead of closing a0.8.5's new sheets:
  - a word's readings (`.wd-line-pop`, `lib/words.js`) leaves `/words/fa-en/study` for `/words/fa-en/`;
  - the Vocabulary list (`lib/vocab.js`) leaves the reader for `/m/books/`, and the player for `/m/videos/`.

  Neither registers `ParsehPage.pushBack`/`Devkit.pushBack`, where the Words cloud and a0.8.4's Words sheets do. It was reported to Parseh's coordinator with the way to see it, and the app works around nothing. The check records each case and says them together at its end, so its later parts still run.

### Second run: the three cells that had run, all their suites, with the first mends (17:14–18:27 UTC)

These were the phone sideways, the tablet upright and the tablet sideways. Each ran on a freshly wiped emulator, through `tools/acceptance/run-cell.sh`, on the APKs above. The suites came from the `a085-app` working tree.

- **98, 96 and 96 checks passed.** Every suite that had passed before passed again, and so did:
  - words-after;
  - words-list: Your words and its four sheets, all above the bar, the last buttons ending at 374/388 sideways on the phone, 1,234/1,248 and 754/768 on the tablet;
  - words-cards, after its mend: داخل opens after the answer, and the Persian line;
  - sync-device and launch-device.
- The tablet upright's platform red did not recur.
- **Red in all three cells:**
  - pages-a085, Parseh's fault above;
  - words-device and words-readings, which drew `riva` before `forno` (mended next);
  - locked sync, "Failed to fetch" after the individual fetch, at the same step in each cell.
- **The locked-sync cause.** a0.8.5's `lib/parseh.js` `shelfWatch` reloads an open shelf when the page is shown again and the shelf has moved, as it has after a fetch. The screen coming back is such a showing. The check's request was in flight across that reload, and the reload cut it. This is a0.8.5 working as built (shelf-after-sync), not a fault. The check now asks again once the page is back (`transfer_directions.after_wake`).

### Third run: the rest (18:29–19:18 UTC)

- **Phone upright, the whole cell** on a fresh emulator: everything passed (105 checks) except pages-a085's back, Parseh's fault above.
  - Locked sync covered the hourly worker's timeout.
  - The individual fetch, words-device (with `forno` the only new word) and words-readings all passed.
- **Tablet sideways**, the mended suites alone: locked-sync, words-device and words-readings all passed, with 12 checks.
- In neither run did the page reload during the request, so `after_wake`'s second ask was not exercised.
- Each run lost adb once, at most. The suites went on after it and passed.

## Not run, and not covered

- **The mended locked-sync, words-device and words-readings** passed on the phone upright and the tablet sideways. They were not run again on the phone sideways or the tablet upright. Those two forms are left, under the lighter rule.
- **No `record.json` was written.** The provisional check never passed all four cells in one run, and it cannot while pages-a085 holds Parseh's back fault.
- **A real phone**, and the owner's own device's gesture bar and keyboard: these are the owner's check.
- **From the a0.8.5 hand-overs, not driven on the device:**
  - the function words' cloud;
  - bump and cram;
  - the meanings' pictures;
  - Forget all words… at the list's foot;
  - the shelves after sync with a page left open (`lib/appholds.js`);
  - the sentence model (which the app does not show).
  Parseh's own app-mode suites drove those in Chromium.
- **A pack synced from a computer and studied offline** was covered by the existing checks: words-device ("no device build, unpaired, offline and reachable launches, fetched thin pack") and sync-device, with fixture packs built at `PACK_RULES` 5. Mizan's real pack was not built.

## Next week: build 10

The branch `a085-app` already holds build number 10 and the mended checks. Next week's steps:
1. Pin the published a0.8.5 in `parseh.lock`, by `docs/releasing.md`, "Pin the upstream release", steps 1–3.
2. Update that section's first paragraph.
3. Tag `android-a0.8.5-10` locally, and run `tools/release-check.sh android-a0.8.5-10` with `PARSEH_CHECK_PORTS="5564 5566"`.

pages-a085 stays red until Parseh's back fault is mended in the published a0.8.5.
