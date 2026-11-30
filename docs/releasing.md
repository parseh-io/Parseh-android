# Releasing Parseh for Android

An Android tag prepares a candidate. The owner can install the signed candidate on a phone, then publish those same bytes in a separate action. The release key stays on the owner’s machine. Each website download has a SHA-256 sidecar.

## Pin the upstream release

Build 3 pins the released Parseh a0.7.2 archive at SHA-256 `8b3c7bfbb72f94c7ee24c487b72748f71a06deaca193815ea5c5cd3d5778749d`. Builds 1 and 2 pinned a0.7.1 at `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff`. The shell needs a0.7.2 or later: it reads `/__ready`, `/__work` and `parseh:job-sent`. [Upstream release](https://github.com/parseh-io/Parseh/releases/tag/a0.7.2)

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

## Build, compare and test

1. Use the native dependency release pinned in `gradle/wheelhouse.lock`. To prepare a new wheelhouse, run `tools/wheels/build.sh /absolute/output/wheelhouse`, then `python3 tools/wheels/package.py /absolute/output/wheelhouse parseh-android-wheels-cp312.zip`. Publish the wheelhouse, checksum and corresponding sources together as a dependency prerelease. Set its tag and SHA-256 in the lock. [Native sources and model notices](native-sources.md)
2. The release workflow builds two unsigned APKs from independent clean checkouts with separate Gradle output directories. Both jobs set `SOURCE_DATE_EPOCH=0` to select hash-based Python bytecode and `PYTHONHASHSEED=0` to keep compilation deterministic. Timestamp-based `.pyc` headers can differ between checkouts. Each job checks its nested upstream zip against the lock, then CI runs `cmp` on the two APKs. Check the **Compare unsigned release builds** and **Installed app** jobs before taking the `unsigned-primary` artifact for signing. Record the Android commit, upstream digest, package ID `io.parseh.app`, version code, APK size and SHA-256. Investigate any difference. CI checks both APK ZIP alignment and ELF load-segment alignment, including Python extension libraries inside Chaquopy assets. Run the installed APK on a 16 KB device as well. [Android page-size guide](https://developer.android.com/guide/practices/page-sizes)
3. Run the phone and tablet acceptance tests on the release inputs. Include rotation while editing, split screen, process death and draft recovery, the share inbox while open and closed, backup export and restore, and pairing, bidirectional sync and job completion against a fresh computer install. Record Android and WebView versions with the playback result. For build 2, verify the screen-off first sync, device upload, single-file fetch, engine recovery and long hourly run in each orientation. [Screen-lock qualification](screen-lock.md)
4. Test an **in-place update** on a disposable install containing a studio draft, study history, media, pairings and a pending shared file. Interrupt the update while installing its writable tree and reopen it. Verify the data and stable installation identity survive, the newest code runs, and removed program files are gone. The CI build also exercises interrupted extraction and data preservation with the updater embedded in the APK. The two release manifests identify shipped files. Keep user-created files anywhere in the tree, preserve collisions before replacing them, and complete or recover extraction before opening the server. The inbox lives outside the tree.

**Retest the existing candidate after a runner correction.** Land the acceptance-runner fix on the default branch. Copy `Candidate run` and `Unsigned SHA-256` from the draft and dispatch **Retest existing Android APKs** on that branch. Its four emulators use the original run’s debug APK, share sender and compared unsigned release. Each also cold-starts the production variant. The tag and APKs stay in place.

```sh
gh workflow run retest.yml --ref main -f tag=android-a0.7.2-3 \
  -f candidate_run="$CANDIDATE_RUN" -f unsigned_sha256="$UNSIGNED_SHA256"
```

Use the newest dispatch for these candidate inputs. The four matrix cells and the final **Accepted candidate** job must pass together. If the runner changes again, dispatch a new retest. During publication, supply its Actions run ID in the optional `retest_run` field, or append `-f retest_run="$RETEST_RUN"` to the publish command below. An APK correction requires a new Android build number and tag. [Retest workflow](../.github/workflows/retest.yml)

**Waive a known upstream failure.** If a cell fails for a recorded upstream reason, the owner can accept the candidate without it. Add an entry to `.github/release-waivers.json` on the default branch naming the tag, candidate run, unsigned SHA-256, retest run, waived cells, reason and the release due to fix it. Then publish with `-f retest_run="$RETEST_RUN" -f use_waiver=true`. Every cell that isn't waived must pass in that retest, which must also be the newest for these inputs. Remove the entry once the fix ships. [Waiver check](../.github/workflows/acceptance-waiver.py)

**Backups.** Use Parseh's Settings → Backups to save a backup outside app storage and restore it in a fresh install. Include a large backup in the test so the save exercises the streaming `saveUrl` path. Android's cloud backup has a 25 MB limit per app. The shell stores the writable tree, inbox and installation identity in private `noBackupFilesDir` and excludes app data from cloud backup and device transfer. Check the manifest and backup rules on both sides of Android 12. Some manufacturers still transfer data between devices when `allowBackup="false"` alone is set. Clearing storage or uninstalling removes the person's local copy. A development APK uses a debug signing certificate. Export a Parseh backup before replacing that install with the owner-signed release and restore it afterward. [Android Auto Backup](https://developer.android.com/identity/data/autobackup)

## Sign and publish the APK

1. **Use the existing Parseh release key for every update.** On Bruno’s signing machine the keystore is `/home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12` and the key alias is `parseh`. Keep encrypted copies of the keystore in two separately recoverable places and the credentials in the owner’s password manager. To verify a backup, open it with `keytool -list -v -alias parseh -keystore /path/to/backup.p12` and compare its public SHA-256 certificate fingerprint with the registered signing certificate. [Android app signing](https://developer.android.com/studio/publish/app-signing)

2. Commit the release inputs and Android build number. Push the release commit and its tag, e.g. `git tag android-a0.7.2-3` and `git push origin android-a0.7.2-3`. The **Android app** workflow builds twice, compares the unsigned APKs, runs the phone/tablet acceptance matrix and prepares a GitHub draft. Its notes record the CI run and unsigned checksum. [Candidate workflow](../.github/workflows/app.yml)
3. On Bruno’s signing machine, paste this block into a terminal. It opens the Android checkout and sets up JDK 21 and Android Build Tools 37.0.0. The signing script uses GitHub CLI, jq and Python 3.11+ to verify the candidate and upload the signed APK and checksum to the draft. The first use asks you to verify and register the public signing certificate fingerprint.

   ```sh
   cd /home/bruno/allCoding/HelperSoftware/Parseh-android
   export ANDROID_HOME=/home/bruno/Android/Sdk
   export ANDROID_SDK_ROOT="$ANDROID_HOME"
   export JAVA_HOME=/home/bruno/jdks/temurin-21
   export PATH="$JAVA_HOME/bin:$ANDROID_HOME/build-tools/37.0.0:$PATH"

   tools/sign-candidate.sh android-a0.7.2-3 /home/bruno/allCoding/HelperSoftware/AndroidSigningKeys/parseh-signing.p12 parseh
   ```

4. On the phone, sign in to GitHub with the owner account and open the draft for `android-a0.7.2-3` under Releases. Under **Assets**, download **parseh-android.apk**. Open the downloaded file, confirm the installation or update, and test Parseh on the phone before publication. Make corrections under a new tag and Android build number if a candidate needs replacing. [Android releases](https://github.com/parseh-io/Parseh-android/releases)
5. When ready, run **Actions → Publish tested Android APK** from the default branch with the candidate tag. The action checks the completed tag run, signed contents, certificate, sidecar and draft assets, then publishes the existing draft as the latest release. It does not rebuild or re-sign. The CLI equivalent is:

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
