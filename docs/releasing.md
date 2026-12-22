# Releasing Parseh for Android

An Android tag prepares a candidate. The owner can install the signed candidate on a phone, then publish those same bytes in a separate action. The release key stays on the owner’s machine. Each website download has a SHA-256 sidecar.

## Pin the upstream release

Build 11 pins the released Parseh a0.8.6 archive at SHA-256 `3510371184e29868c41c0a5a81ff6c54be7eefbfb726fec423e41737ea64b4a3` (release commit `1eba13a8bf0485cf038a69134c5b66296830ad8d`). Build 10 pinned a0.8.5 at `331816e216b5234a3b5311b6d8ea4a6fb8060716f981daa9a1ed68776521cff8`. Build 9 pinned a0.8.4 at `f39ce7b566db24f20160893188770a93dac91b717350b4f40fb9234fb68041eb`. Build 8 pinned a0.8.3 at `61f00453632c97865cdad5bb62b3fcac67bfe03fded96d872e6999224fd373e3`. Build 7 pinned a0.8.2 at `5b64467abe94a2d1c36e9c58cfb7d20e74bb1741237f39d7473d302947733f47`. No Android build was released on a0.8.1: build 6 pinned it at `efede7bd50721fc708b94d1b0f3a5c4c6783afdb1f922756fe696e4678b41251` and was set aside for build 7. Build 5 pinned a0.8.0 at `ae8339386dddcb9c12e7d392cd43b483d0a6f24b6c2ab43cfcac1e3a52c89ebc`. Build 4 pinned a0.7.5 at `03c6dc6df9bebc0cd8b71bda9b97340c3bc5383bedd41758740d8bae7676a207`. No Android build was released on a0.7.3 or a0.7.4. Build 3 pinned a0.7.2 at `8b3c7bfbb72f94c7ee24c487b72748f71a06deaca193815ea5c5cd3d5778749d`. Builds 1 and 2 pinned a0.7.1 at `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff`. The shell needs a0.7.5 or later: it reads `/__ready`, `/__work` and `/__work/pending`, posts shared answers to `/__answers/incoming` and the network to `/__network`, and Parseh calls its `:build` process. [Upstream release](https://github.com/parseh-io/Parseh/releases/tag/a0.8.5)

1. Open the published tag's **Assets**. Use the zip made by Parseh's release workflow and the adjacent `.zip.sha256`. The workflow packages a single directory containing `VERSION` and `.parseh-release.json`, which records the commit and each shipped file's size and SHA-256. [Upstream release workflow](https://github.com/parseh-io/Parseh/blob/main/.github/workflows/release.yml)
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
3. Run the release check. It needs the Android SDK with Build Tools 37.0.0, emulator 37.3.10 or later (37.2.13 crashed during film playback) and the API 36 Google APIs x86_64 system image, JDK 21, GitHub CLI, jq, and the computer-side job tools: ffmpeg, XeLaTeX with `siunitx` and `physics`, dvisvgm and poppler-utils. From build 8 it also needs OPUS-MT's converted models, read and never changed, for the translator's reference tests: the `dist/` of `../Parseh-translator-models`, or another folder named by `PARSEH_OPUSMT_DIST`. [The app's translator](translator.md#held-to-the-reference) The first run creates two emulators (Pixel 7 and Pixel Tablet), a Python environment for the suites and a wheelhouse cache under `build/release-check/`. It takes about 50 minutes and needs no attention. `source tools/android-env.sh` sets up the Android SDK, JDK 21 and Python 3.12 on the owner's machine, and says if one is missing. The release scripts also load it themselves. To use other paths, set `ANDROID_HOME`, `JAVA_HOME` or `PARSEH_BUILD_PYTHON` before loading it. [Environment](../tools/android-env.sh)

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android
   source tools/android-env.sh
   tools/release-check.sh android-a0.7.2-3
   ```

   The script builds from a clean checkout of the tag. It runs the unit tests and the interrupted-update replay, checks the payload against `parseh.lock`, checks 16 KB zip and ELF alignment, and checks the release identity. Then it runs the four device cells, each on a freshly wiped emulator: the phone and tablet, upright and sideways. Each cell cold-starts the production variant with a throwaway certificate and runs the full suite against a fresh computer install from the same Parseh zip. The phone covers the hourly worker's timeout upright and refused notifications sideways. The suite covers rotation while editing, split screen, process death and draft recovery, the share inbox open and closed, backup export and restore, imports, the bridge, pairing, two-way sync and jobs, and the screen-off checks. [Screen-lock qualification](screen-lock.md) · [Release check](../tools/release-check.sh)
4. The result is in `build/release-check/<tag>/`: `record.txt` lists each check, `cells/` holds every log, and `record.json` names the commit and the unsigned APK's SHA-256 once everything passes. Each cell also keeps the device log (`cells/*.logcat`), with a `--- adb lost` line wherever adb lost the emulator. If a cell failed only because adb lost the emulator, rerun the cells that did not pass with `tools/release-check.sh --retry <tag>`. It keeps the build and host checks after confirming the commit and digest, and writes `record.json` only once all four cells have passed. `tools/release-check.sh --host-only <tag>` stops after the build and the host checks and starts no emulator. Its `record.json` says `device_cells` `not run`, where a full check says `passed`, and signing accepts either. Use it only for a build whose app code is that of the last fully checked build and whose one change is the pinned Parseh archive, and name that build in the validation page. Earlier attempts' logs stay in `cells/attempt-N/`. Any other failure stops publication: fix it, move the tag to the fixed commit (it isn't pushed yet), and run the full check again. Write the notable results in `docs/validation-<version>.md`.

The suites also test an **in-place update** of a disposable install containing a studio draft, study history, media, pairings and a pending shared file, interrupted while it installs its writable tree. The data and stable installation identity must survive, the newest code must run, and removed program files must be gone. The two release manifests identify shipped files. Keep user-created files anywhere in the tree, preserve collisions before replacing them, and complete or recover extraction before opening the server. The inbox lives outside the tree.

**Backups.** Use Parseh's Settings → Backups to save a backup outside app storage and restore it in a fresh install. Include a large backup in the test so the save exercises the streaming `saveUrl` path. Android's cloud backup has a 25 MB limit per app. The shell stores the writable tree, inbox and installation identity in private `noBackupFilesDir` and excludes app data from cloud backup and device transfer. Check the manifest and backup rules on both sides of Android 12. Some manufacturers still transfer data between devices when `allowBackup="false"` alone is set. Clearing storage or uninstalling removes the person's local copy. A development APK uses a debug signing certificate. Export a Parseh backup before replacing that install with the owner-signed release and restore it afterward. [Android Auto Backup](https://developer.android.com/identity/data/autobackup)

## Sign and publish the APK

1. **Use the existing Parseh release key for every update.** On Bruno’s signing machine the keystore is `/home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12` and the key alias is `parseh`. Keep encrypted copies of the keystore in two separately recoverable places and the credentials in the owner’s password manager. To verify a backup, open it with `keytool -list -v -alias parseh -keystore /path/to/backup.p12` and compare its public SHA-256 certificate fingerprint with the registered signing certificate. [Android app signing](https://developer.android.com/studio/publish/app-signing)

2. After the release check passes, push the release commit and its tag: `git push origin main android-a0.7.2-3`. The **Android app** workflow builds the unsigned APK in a few minutes and prepares a GitHub draft. Its notes record the run and the unsigned checksum. [Candidate workflow](../.github/workflows/app.yml)
3. On Bruno’s signing machine, paste this block into a terminal. It opens the Android checkout and sets up JDK 21 and Android Build Tools 37.0.0. The signing script uses GitHub CLI, jq and Python 3.11+. It first checks that the draft's unsigned APK has the SHA-256 in your passing `record.json`, so the draft is exactly what you built and tested. Then it signs and uploads the signed APK and checksum to the draft. The first use asks you to verify and register the public signing certificate fingerprint.

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android
   source tools/android-env.sh

   tools/sign-candidate.sh android-a0.7.2-3 /home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12 parseh
   ```

4. On the phone, sign in to GitHub with the owner account and open the draft for `android-a0.7.2-3` under Releases. Under **Assets**, download **parseh-android.apk**. Open the downloaded file, confirm the installation or update, and test Parseh on the phone before publication. Make corrections under a new tag and Android build number if a candidate needs replacing. [Android releases](https://github.com/parseh-io/Parseh-android/releases)
5. When ready, run **Actions → Publish tested Android APK** from the default branch with the candidate tag. The action checks that the draft comes from the tag's build run, and checks the signed contents, certificate, sidecar and draft assets, then publishes the existing draft as the latest release. It does not rebuild or re-sign. The CLI equivalent is:

   ```sh
   gh workflow run publish.yml --ref main -f tag=android-a0.7.2-3
   ```

6. Point the website button to `https://github.com/parseh-io/Parseh-android/releases/latest/download/parseh-android.apk` and its checksum to the same URL plus `.sha256`. A permanent link to build 2 uses `/releases/download/android-a0.7.2-3/parseh-android.apk`. The links become available when the signed draft is published. A native dependency release is a prerelease and should never be marked latest. [Publish workflow](../.github/workflows/publish.yml)

## Verification and Google Play

Rules checked **28 November 2026**. Recheck Google's rollout and fees when registering and again before publishing.

- On 30 September 2026 verification began for participating stores in Brazil, Indonesia, Singapore and Thailand. Google's 19 November update says expansion begins in January 2027 with seven distributors and will gradually reach all installation sources on certified devices. This matters for the APK downloaded from parseh.io. [November rollout announcement](https://developer.android.com/blog/posts/android-developer-verification-2027)
- For public distribution, the owner can verify through Play Console, including apps distributed outside Play, or register for full distribution in Android Developer Console for a one-time US$25. The owner supplies identity documents, registers `io.parseh.app` and supplies the signing certificate's SHA-256. An existing package can require a signed proof-of-ownership APK. [Console choices and fee](https://support.google.com/android-developer-console/answer/16604405) · [Package registration](https://developer.android.com/developer-verification/guides/android-developer-console)
- For Play, the personal account currently has a one-time US$25 fee, identity checks and verification of access to a real Android device. Submit an Android App Bundle. Configure Play App Signing with the **existing website signing key** and use a separate upload key for the AAB so updates from either channel can retain app data. [Play registration](https://support.google.com/googleplay/android-developer/answer/6112435) · [Device verification](https://support.google.com/googleplay/android-developer/answer/14316361) · [Play App Signing](https://developer.android.com/studio/publish/app-signing)
- For personal accounts created after 13 November 2023, at least **12 testers** must stay opted in continuously for the preceding **14 days** before the owner can apply for production access. Keep feedback from the closed test for that application. [Google Play testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465)

## Needed from Parseh

The published a0.7.1 zip supplies the release inputs. The Android validation report records the Markdown picker, refused-notification and warm-share receipt issues reproduced in the upstream pages. [Validation and upstream findings](validation.md)
