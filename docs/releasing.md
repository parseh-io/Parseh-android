# Releasing Parseh for Android

An Android tag prepares a candidate. The owner signs it and publishes those same bytes in a separate action, then updates their own phone from the published release. The release key stays on the owner’s machine. Each website download has a SHA-256 sidecar.

## Pin the upstream release

Build 12 pins the released Parseh a0.8.7 archive at SHA-256 `11aa2ad891f21c820125362646085fd17d6f0d0b0b43e071abaea3519adc24d7` (release commit `1a088dac286ab7fefeb8141e11fbd6927574ba57`). Build 11 pinned a0.8.6 at `3510371184e29868c41c0a5a81ff6c54be7eefbfb726fec423e41737ea64b4a3`. Build 10 pinned a0.8.5 at `331816e216b5234a3b5311b6d8ea4a6fb8060716f981daa9a1ed68776521cff8`. Build 9 pinned a0.8.4 at `f39ce7b566db24f20160893188770a93dac91b717350b4f40fb9234fb68041eb`. Build 8 pinned a0.8.3 at `61f00453632c97865cdad5bb62b3fcac67bfe03fded96d872e6999224fd373e3`. Build 7 pinned a0.8.2 at `5b64467abe94a2d1c36e9c58cfb7d20e74bb1741237f39d7473d302947733f47`. No Android build was released on a0.8.1: build 6 pinned it at `efede7bd50721fc708b94d1b0f3a5c4c6783afdb1f922756fe696e4678b41251` and was set aside for build 7. Build 5 pinned a0.8.0 at `ae8339386dddcb9c12e7d392cd43b483d0a6f24b6c2ab43cfcac1e3a52c89ebc`. Build 4 pinned a0.7.5 at `03c6dc6df9bebc0cd8b71bda9b97340c3bc5383bedd41758740d8bae7676a207`. No Android build was released on a0.7.3 or a0.7.4. Build 3 pinned a0.7.2 at `8b3c7bfbb72f94c7ee24c487b72748f71a06deaca193815ea5c5cd3d5778749d`. Builds 1 and 2 pinned a0.7.1 at `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff`. The shell needs a0.7.5 or later: it reads `/__ready`, `/__work` and `/__work/pending`, posts shared answers to `/__answers/incoming` and the network to `/__network`, and Parseh calls its `:build` process. [Upstream release](https://github.com/parseh-io/Parseh/releases/tag/a0.8.7)

1. Open the published tag's **Assets**. Use the zip made by Parseh's release workflow and the adjacent `.zip.sha256`. The workflow packages a single directory containing `VERSION` and `.parseh-release.json`, which records the commit and each shipped file's size and SHA-256. [Upstream release workflow](https://github.com/parseh-io/Parseh/blob/main/.github/workflows/release.yml)

   The zip can also be pinned and checked before Parseh publishes it, when it is the very file to be published, built at the release commit with Parseh's `lib/release.py`. After publication, compare the published `.sha256` with `parseh.lock` before pushing the tag. If they differ, pin the published zip and run the full check again. Build 12 was pinned this way.
2. In an empty temporary directory, download both assets and check the bytes. For example, to reproduce the build 1 input check:

   ```sh
   version=a0.7.1
   archive="parseh-$version.zip"
   asset_url="https://github.com/parseh-io/Parseh/releases/download/$version/$archive"
   curl --fail --location --output "$archive" "$asset_url"
   curl --fail --location --output "$archive.sha256" "$asset_url.sha256"
   sha256sum --check --strict "$archive.sha256"
   unzip -p "$archive" "parseh-$version/VERSION"
   ```

3. Put the version, the exact HTTPS asset URL and the verified 64-digit SHA-256 in `parseh.lock`. From the Android checkout, run `python3 tools/payload.py --variant release --output build/payload/parseh.zip`. This verifies the published sidecar against the lock, checks the downloaded bytes, checks the version in both archive records and stages the intact zip. Verify the zip inside the APK against the same digest. Supply the identical zip to the temporary computer install in CI.
4. Increment Android's integer `versionCode` on every publication. Settings and the installer identify build 3 as `a0.7.2 (3)`. An Android-only fix can reuse the upstream lock and increment the build number.

**Development.** From the Android checkout, stage the local test version with the following command. The helper carries tracked working-tree edits into a disposable snapshot and uses upstream's own release builder, export rules and audit. Stage a new upstream source file in the development checkout to include it. Point all running test servers at unpacked disposable trees. The release variant rejects `--checkout`. A development checkout may be ahead of the pinned release: the staged zip then carries the checkout's own `VERSION`, and `parseh.lock` stays unchanged. In Gradle, pass `-PparsehCheckout=<checkout>`.

```sh
python3 tools/payload.py --variant debug --checkout ../Parseh --output build/payload/parseh.zip
```

## Check an unpublished archive

For a rehearsal use the upstream builder’s zip, its independently supplied SHA-256 and the checkout at the commit recorded inside it. Keep `parseh.lock` unchanged. For example, from the Android worktree with the SDK environment loaded:

```sh
export TMPDIR="$HOME/.cache/parseh-android-a080"
mkdir -p "$TMPDIR"
checkout="$(realpath ../Parseh-a0.8.0-provisional)"
zip="$checkout-dist/parseh-a0.8.0.zip"
sha=ee98ecbdc50e0f052cc66c5cac4d50ae7a6d16e52f740f7b71ef392b2e9565d7
python3 tools/payload.py --variant debug --archive "$zip" --sha256 "$sha" --output build/payload/parseh.zip
tools/release-check.sh --provisional "$zip" "$sha" "$checkout" android-a0.8.0-5
```

The zip may be a rehearsal's, named by its tag as Parseh's `lib/release.py build --tag` names it, for example `parseh-a0.8.4-rc1.zip`. Its folder and manifest then say `a0.8.4-rc1` while `VERSION` says `a0.8.4`, and the APK is named for `a0.8.4`. Gradle accepts `-PparsehArchive="$zip" -PparsehSha256="$sha"` for debug and the unsigned, non-debuggable `provisional` build type. Release refuses these inputs. The rehearsal checks both APKs with the same suites, using a disposable copy of the upstream fixtures. Its record lives under `build/release-check/provisional-<tag>/`, outside the signing script’s lookup. After pinning, move the unpushed tag to the pin commit and run the full check again without `--provisional`. The identity check wants the tag's build number to be the one in `app/build.gradle.kts`. Before the pin commit raises it, rehearse under the current number, in a disposable clone if the tag must not exist in the checkout yet.

## Build and test, on your machine

**All checks run locally, before the tag, as for Parseh.** GitHub only builds the unsigned APK and leaves it in a draft. Signing then refuses that draft unless its bytes are exactly the build you checked here. The builds are reproducible: both builders set `SOURCE_DATE_EPOCH=0` (hash-based Python bytecode) and `PYTHONHASHSEED=0`, and build 2's APK came out byte for byte the same on GitHub's two builders and two local checkouts.

1. Use the native dependency release pinned in `gradle/wheelhouse.lock`. To prepare a new wheelhouse, run `tools/wheels/build.sh /absolute/output/wheelhouse`, then `python3 tools/wheels/package.py /absolute/output/wheelhouse parseh-android-wheels-cp312.zip`. Publish the wheelhouse, checksum and corresponding sources together as a dependency prerelease. Set its tag and SHA-256 in the lock. [Native sources and model notices](native-sources.md)
2. Commit the release inputs and the Android build number, and tag the commit locally, e.g. `git tag -a android-a0.7.2-3 -m "Parseh for Android a0.7.2 (3)"`. Don't push yet.
3. Run the release check. It needs the Android SDK with Build Tools 37.0.0, emulator 37.3.10 or later (37.2.13 crashed during film playback) and the API 36 Google APIs x86_64 system image, JDK 21, GitHub CLI, jq, and the computer-side job tools: ffmpeg, XeLaTeX with `siunitx` and `physics`, dvisvgm and poppler-utils. From build 8 it also needs OPUS-MT's converted models, read and never changed, for the translator's reference tests: the `dist/` of `../Parseh-translator-models`, or another folder named by `PARSEH_OPUSMT_DIST`. [The app's translator](translator.md#held-to-the-reference) The first run creates the emulators it needs (Pixel 7, and Pixel Tablet for every cell), a Python environment for the suites and a wheelhouse cache under `build/release-check/`. **One command, about 30 minutes, by default**: the build and the host checks take 2–3 minutes, then ONE emulator runs the default set (see below). Every cell took 3 h 34 min for build 12 (28 December 2026: the build and the host checks 2 min 8 s, then 71 units) and runs only when the app's own code changed. In that check the default set's 8 units took 17 min 39 s, and Parseh's pages with the work cards 11 min 46 s more, on the phone upright. `source tools/android-env.sh` sets up the Android SDK, JDK 21 and Python 3.12 on the owner's machine, and says if one is missing. The release scripts also load it themselves. To use other paths, set `ANDROID_HOME`, `JAVA_HOME` or `PARSEH_BUILD_PYTHON` before loading it. [Environment](../tools/android-env.sh)

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android
   source tools/android-env.sh
   tools/release-check.sh android-a0.7.2-3
   ```

   The script builds from a clean checkout of the tag. It runs the unit tests and the interrupted-update replay, checks the payload against `parseh.lock`, checks 16 KB zip and ELF alignment, and checks the release identity. Then it decides what runs on a device and writes why in `scope.json` (`tools/release_scope.py`):
   - **The default set**, on one freshly wiped emulator (Pixel 7, upright), one unit after another: the **release smoke** (the production, non-debuggable variant, signed with a throwaway certificate, starts and shows the hub's Books); the **upgrade cell** (the previous tag's build updated in place by this one, see below); and the app's own seams on the **debug** APK, whose WebView the suites drive through DevTools: locked sync with the lock cases visible, first, directions, recovery and idle; the boot case; the whole suite (keyed server and app-mode pages, edit with rotation, split screen and process death, the in-place reinstall, the share inbox open and closed, the bridge, imports through the pickers, one pairing and two-way sync, the platform doors); answers; the sync pages; and, from build 12, the Dehkhoda view on its debug-only stand-in (site-view, about 4 minutes); and, from build 13, what a person does first (reading-device: a word's cloud in a book, a video, the Dictionary door, the Texts shelf, a translation by the app's own translator, the network off and on; 1 min 18 s on 29 December 2026). In build 13's rehearsal, on 29 December 2026, the whole check with Parseh's pages took 34 min 42 s from start to end, 3 min 39 s of it before the emulator was up; four of its 17 units stopped early, and run whole afterwards they took 1 min 29 s more in all, so a green check of this set takes about 36 minutes.
   - **Every cell**: phone and tablet, upright and sideways, each with the long suites as well (the hourly worker's case, stays-alive, responsive, work-cards; refused notifications sideways on the phone). They run when the app's own code changed since the previous tag (`app/src`, `tests/sender`, or `app/build.gradle.kts` beyond the build number), when there is no previous tag, or with `--all-cells`. Still one emulator at a time: two booted together on a loaded computer were where adb was lost.
   - **Parseh's pages inside the app** (the Words suites, a0.8.5's pages, the launch check), and from build 13 the work cards when Parseh's job files changed: added when the payload's page files differ between the previous build and this one, by the two payload manifests and the broad list in `tests/android/pages.json` (it may run them needlessly, never skip them wrongly); when there is no previous payload; or with `--with-pages`. Otherwise Parseh's own `tests/app_*.mjs` hold those pages.
   - **A busy computer refuses the device tier.** Before the first emulator boots, the check reads the computer's 5-minute load average. Above the limit (half the cores, 12 on the owner's 24-core computer; `PARSEH_CHECK_MAX_LOAD` changes it), it runs no device unit and says so in plain words: `record.json` says `result` `not run` and `device_cells` `not run: the computer was busy (load L, limit M)`, never a red and never a pass, and the signing script refuses it. The build and the host checks are kept: `tools/release-check.sh --resume <tag>` runs the device tier when the computer is quiet, and that is not the one retry. The command exits 3. The rule comes from 25 December 2026: at load 22–27 the emulator's own Dialer, Settings, System UI and keyboard stopped answering and every unit timed out, which says nothing about the build.
   - **Another app's ANR marks a red as the environment's.** Each unit keeps the device log of its own time (`cells/<unit>.logcat-window`). When Android logged that another app was not responding (`ANR in <package>`, any package but Parseh's), the unit's entry says `environment` with those packages, and the check's last line names those reds apart: "red, the environment's: … (ANR in …)" and "red, the app's or the check's: …". An environment's red is still red: it is not signed, and the one retry is for it.
   - **Each suite is its own unit**: its own log (`cells/<cell>__<suite>.log`), its own entry in the record, and a floor of PASS lines (`tests/android/expected-passes.json`). A unit that printed fewer is red, whatever its exit, so a suite that stopped early or skipped its subject cannot pass. A retry reruns only the units not passed.
   - **Nothing is downloaded** once the parts are kept: the pinned Parseh archive from `build/release-check/payloads/` (`PARSEH_PAYLOAD_CACHE`; the first check of a new pin downloads it once and keeps it), Parseh's fixtures from the local Parseh repository (`PARSEH_CHECKOUT`, default `../Parseh`), the previous build from `build/release-check/<prev-tag>/`. [Screen-lock qualification](screen-lock.md) · [Release check](../tools/release-check.sh) · [Scope](../tools/release_scope.py)
4. The result is in `build/release-check/<tag>/`: `record.txt` lists each check, `cells/` holds every log, `attempts/<n>/` holds each attempt and each cell's result, and `record.json` names the commit and the unsigned APK's SHA-256 once the build may be signed. Each cell also keeps the device log (`cells/*.logcat`), with a `--- adb lost` line wherever adb lost the emulator. [Record](../tools/release_record.py)
   - **`record.json`'s `result`** is `pass` only when every planned unit passed (`device_cells` `passed`; `set` says `default` or `all-cells`, `scope` why, `units` which), and `host-only` when no device ran (`device_cells` `not run`). It also keeps every attempt (`attempts`): each cell's result, its number of PASS lines, the error lines of a red (`red`), and the subjects a suite did not reach (`UNCHECKED:` lines, listed in `unchecked` with the cells that printed them; they are not PASS lines).
   - **One retry, with its cause.** If a cell went red for a reason that is not the build's (adb lost the emulator, say), rerun the cells that did not pass with `tools/release-check.sh --retry --cause "what made it red" <tag>`. It keeps the build and host checks after confirming the commit and digest. The record keeps the cause beside the red it retried. A check has at most one retry: a second is refused, and a cell still red after it means finding the cause, mending it, and running the full check again. From build 13 a unit that went red is not rerun into green (the owner's rule of 29 December 2026: a release has no reds, and none is carried as an old one): its cause is found and mended, and the full check runs again. What a suite did not reach (`unchecked`) is named in the validation page with why.
   - **Host-only.** `tools/release-check.sh --host-only <tag>` stops after the build and the host checks and starts no emulator. Its `record.json` says `host-only`, never `pass`, and the signing script refuses it unless given `--accept-host-only`. Use it only for a build whose app code is that of the last fully checked build and whose one change is the pinned Parseh archive, and name that build in the validation page. Nothing in the script checks that condition: it is yours.
   - Earlier attempts' logs stay in `cells/attempt-N/`. Any other failure stops publication: fix it, move the tag to the fixed commit (it isn't pushed yet), and run the full check again. Write the notable results in `docs/validation-<version>.md`, with every red and its cause.
   - Records written before a0.8.7 kept no attempts. A full one (builds 5–10) is still accepted for signing and said to be of that kind; build 11's, which said `pass` for a host-only check, is refused and must be made again.

The host checks also replay an **in-place update** of the writable tree, on the computer, with the payload's own `lib/updater.py` and two small made-up versions (`tests/android/storage_update.py`): a studio draft, study history, media, pairings and a pending shared file, interrupted while it installs its writable tree. The data and stable installation identity must survive, the newest code must run, and removed program files must be gone. On the device the suites only reinstall the same APK over itself (`adb install -r`).

**The upgrade cell** updates the previous build to the new one on a device, through what Android shows only. The release check runs it in every check; to run it alone, on a fresh emulator, give it the production or provisional APK under check, the share sender and Parseh at the payload's commit:

```sh
tools/acceptance/upgrade-cell.sh emulator-5554 build/release-check/<tag>/app-release-unsigned.apk \
  build/release-check/<tag>/sender-debug.apk build/release-check/<tag>/upstream
```

- **What it updates from.** The highest `android-*` tag below the build number under check (or the tag given fifth). Its APK is the release check's kept unsigned build, `build/release-check/<prev-tag>/app-release-unsigned.apk`, held to the SHA-256 its `host.json` recorded. That file is byte for byte the APK GitHub built and the owner signed. Only when it is not kept is the published `parseh-android.apk` downloaded, once, into `build/release-check/<prev-tag>/published/` and held to its `.sha256`. Both APKs are signed with one throwaway key, so the update is one signer's, as it is on a phone.
- **What it does, as a person would.** It installs the previous build and renames the device in Settings → Your computers to `upgrade-check-<8 hex>`. It writes a studio document and types a line without saving it, adds a book through Android's file picker, adds a word in Words (by the page's own request; three answers and a review are then written into the file the app made, since this device has no practice pack to answer from), and shares a Review later item from the sender while Parseh is stopped. The toast "Saved for Review later" and no `:engine` process show the item waits in the inbox. Then `adb install -r`.
- **What it checks.** `dumpsys package` must show `firstInstallTime` unchanged, `versionCode` raised and the same signer. The new build's hub must draw within 240 s, and name the new Parseh payload. Settings must name the new build, and the device its run's name. The hub must still count 1 book and 1 document, and the studio must offer the document's unsaved changes back with the line in the editor. The book must be on the shelf, the shared item in Review later, and the word in Your words with its answers and its next review unchanged. Each check is a `PASS:` or `FAIL:` line; the cell is red if any is.
- **How it reads the pages.** By their accessibility tree (`uiautomator`), finding each control by its label. On an emulator image with `ro.debuggable=1` it writes `/data/local/tmp/webview-command-line` (`--force-renderer-accessibility`), and removes it at the end. Even so, under load a drawn page sometimes gave the tree nothing below its app bar. After 25 s of that the cell closes and reopens the app, which comes back on the same page freshly loaded. Each such recovery is a `NOTE:` line, with a screenshot when `UPGRADE_DIAGNOSTICS` names a folder. They are not PASS lines, and they come before the update or after it, never between the pending share and the update.
- **What it does not prove.** It does not prove that the installation identity (`ParsehApp.deviceId()`) is the same, which no page shows: the device's name stands for Parseh's sync store. It does not prove that the inbox file, the draft and `lib/` are byte for byte what they were, the owner's real signing key, a phone's own installer (the package installer's confirmation, Play Protect), an update over more than one build, or Android versions other than the emulator's. No check covers those: the validation page names them as not run ([the list](phone-check.md#what-nothing-covers)).
- **Time.** 8.4 min for the passing run on the owner's computer under load (load 19–36, 24 December 2026), with one hub reload and five reopens, plus 1–4 min to boot the emulator. Without the reopens it is about 5 min.

For the updater on the computer side: the two release manifests identify shipped files. Keep user-created files anywhere in the tree, preserve collisions before replacing them, and complete or recover extraction before opening the server. The inbox lives outside the tree.

**Backups.** Use Parseh's Settings → Backups to save a backup outside app storage and restore it in a fresh install. Include a large backup in the test so the save exercises the streaming `saveUrl` path. Android's cloud backup has a 25 MB limit per app. The shell stores the writable tree, inbox and installation identity in private `noBackupFilesDir` and excludes app data from cloud backup and device transfer. Check the manifest and backup rules on both sides of Android 12. Some manufacturers still transfer data between devices when `allowBackup="false"` alone is set. Clearing storage or uninstalling removes the person's local copy. A development APK uses a debug signing certificate. Export a Parseh backup before replacing that install with the owner-signed release and restore it afterward. [Android Auto Backup](https://developer.android.com/identity/data/autobackup)

## Sign and publish the APK

1. **Use the existing Parseh release key for every update.** On Bruno’s signing machine the keystore is `/home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12` and the key alias is `parseh`. Keep encrypted copies of the keystore in two separately recoverable places and the credentials in the owner’s password manager. To verify a backup, open it with `keytool -list -v -alias parseh -keystore /path/to/backup.p12` and compare its public SHA-256 certificate fingerprint with the registered signing certificate. [Android app signing](https://developer.android.com/studio/publish/app-signing)

2. After the release check passes, push the release commit and its tag: `git push origin main android-a0.7.2-3`. The **Android app** workflow builds the unsigned APK in a few minutes and prepares a GitHub draft. Its notes record the run and the unsigned checksum. [Candidate workflow](../.github/workflows/app.yml)
3. On Bruno’s signing machine, paste this block into a terminal. It opens the Android checkout and sets up JDK 21 and Android Build Tools 37.0.0. The signing script uses GitHub CLI, jq and Python 3.11+. It first checks that the draft's unsigned APK has the SHA-256 in your `record.json`, so the draft is exactly what you built and tested, and says what it is signing: the four cells passed (after a retry, and why, if there was one), or host-only. A host-only record is signed only when `--accept-host-only` follows the alias. Then it signs and uploads the signed APK and checksum to the draft. The first use asks you to verify and register the public signing certificate fingerprint.

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android
   source tools/android-env.sh

   tools/sign-candidate.sh android-a0.7.2-3 /home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12 parseh
   ```

4. Nothing is asked of the owner's phone before publication ([why](#the-owners-phone-check)). The signing script's last line says how to install the draft on a phone: that is possible, not required. Make corrections under a new tag and Android build number if a candidate needs replacing. [Android releases](https://github.com/parseh-io/Parseh-android/releases)
5. When ready, the owner runs **Actions → Publish tested Android APK** from the default branch with the candidate tag. The action checks that the draft comes from the tag's build run, and checks the signed contents, certificate, sidecar and draft assets, then publishes the existing draft as the latest release. It does not rebuild or re-sign. The CLI equivalent is:

   ```sh
   gh workflow run publish.yml --ref main -f tag=android-a0.7.2-3
   ```

6. Point the website button to `https://github.com/parseh-io/Parseh-android/releases/latest/download/parseh-android.apk` and its checksum to the same URL plus `.sha256`. A permanent link to build 2 uses `/releases/download/android-a0.7.2-3/parseh-android.apk`. The links become available when the signed draft is published. A native dependency release is a prerelease and should never be marked latest. [Publish workflow](../.github/workflows/publish.yml)

## The owner's phone check

**It does not hold a release back.** From build 13 on, the owner publishes, then updates their own phone. Their words, on 29 December 2026:

> I update always after publishing, let's do it this way, I trust your internal checks, in my phone I did the update and everything was fine

Signing and publishing stay the owner's, and the signing script's checks are unchanged.

**What the computer cannot check is named, not asked for.** Also the owner's decision of 29 December 2026: what cannot run on this computer is named as not run in each release's record, and nothing more is asked of the owner for it. [The phone check](phone-check.md) has fifteen steps, and says for each what the emulator covers and what nothing covers. In build 12's check, no device unit covered three of them (a word's cloud in a book, the Dictionary door, the Texts shelf), the one translation made on the device was the page's and not the app's own translator's, and the Dehkhoda view was checked on a stand-in, never on the real site. From build 13 the suite reading-device is there for the first four.

**What goes in `docs/validation-<version>.md`:**
- under "Not run", [the list of what nothing covers](phone-check.md#what-nothing-covers), with every suite that did not run in this check and every `unchecked` subject of `record.json`, each with why;
- under "The owner's phone check", what the owner said about their phone, quoted with the date, or that nothing was said. No step gets an answer the owner did not give.

## Verification and Google Play

Rules checked **28 November 2026**. Recheck Google's rollout and fees when registering and again before publishing.

- On 30 September 2026 verification began for participating stores in Brazil, Indonesia, Singapore and Thailand. Google's 19 November update says expansion begins in January 2027 with seven distributors and will gradually reach all installation sources on certified devices. This matters for the APK downloaded from parseh.io. [November rollout announcement](https://developer.android.com/blog/posts/android-developer-verification-2027)
- For public distribution, the owner can verify through Play Console, including apps distributed outside Play, or register for full distribution in Android Developer Console for a one-time US$25. The owner supplies identity documents, registers `io.parseh.app` and supplies the signing certificate's SHA-256. An existing package can require a signed proof-of-ownership APK. [Console choices and fee](https://support.google.com/android-developer-console/answer/16604405) · [Package registration](https://developer.android.com/developer-verification/guides/android-developer-console)
- For Play, the personal account currently has a one-time US$25 fee, identity checks and verification of access to a real Android device. Submit an Android App Bundle. Configure Play App Signing with the **existing website signing key** and use a separate upload key for the AAB so updates from either channel can retain app data. [Play registration](https://support.google.com/googleplay/android-developer/answer/6112435) · [Device verification](https://support.google.com/googleplay/android-developer/answer/14316361) · [Play App Signing](https://developer.android.com/studio/publish/app-signing)
- For personal accounts created after 13 November 2023, at least **12 testers** must stay opted in continuously for the preceding **14 days** before the owner can apply for production access. Keep feedback from the closed test for that application. [Google Play testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465)

## Needed from Parseh

The published a0.7.1 zip supplies the release inputs. The Android validation report records the Markdown picker, refused-notification and warm-share receipt issues reproduced in the upstream pages. [Validation and upstream findings](validation.md)
