# Releasing Parseh for Android

The first release needs the published Parseh a0.7.1 archive, its Android dependencies and a tested release build. The owner signs the APK, tests it on his phones and publishes the download.

## Pin the upstream release

On 28 November 2026 GitHub's public API reported a0.7.0 as the latest release and returned HTTP 404 for the a0.7.1 release. a0.7.0 lacks the mobile contract. Wait for Parseh's owner to publish a0.7.1 before filling in its checksum. [Upstream releases](https://github.com/parseh-io/Parseh/releases)

1. Open the published tag's **Assets**. Use the zip made by Parseh's release workflow and the adjacent `.zip.sha256`. The workflow packages a single directory containing `VERSION` and `.parseh-release.json`, which records the commit and each shipped file's size and SHA-256. [Upstream release workflow](https://github.com/parseh-io/Parseh/blob/main/.github/workflows/release.yml)
2. In an empty temporary directory, download both assets and check the bytes. For the first release, run these commands once the tag is published.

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
4. Increment Android's integer `versionCode` on every publication. Settings and the installer should identify build 1 as `a0.7.1 (1)`. An Android-only fix can reuse the upstream lock and increment the build number.

**Development.** From the Android checkout, stage the local test version with the following command. The helper carries tracked working-tree edits into a disposable snapshot and uses upstream's own release builder, export rules and audit. Stage a new upstream source file in the development checkout to include it. Point all running test servers at unpacked disposable trees. The release variant rejects `--checkout`.

```sh
python3 tools/payload.py --variant debug --checkout ../Parseh --output build/payload/parseh.zip
```

In the 28 November rehearsal the Android helper staged the same bytes as the upstream builder (`cmp`) for commit `9855e77e8525`. The 23,447,480-byte development zip passed its sidecar check. The manifest listed 1,266 files and the only entry under `config/` was `.gitkeep`. The release variant refused both a local checkout and the unpublished digest, producing no archive in either case.

The release download path also succeeded with a temporary test lock pointing to the already published a0.7.0 assets. It verified the 22,927,281-byte archive against both SHA-256 values and checked its internal version records. The Android project's lock still targets a0.7.1.

## Build, compare and test

1. Build the native dependencies on Linux with CPython 3.12, Rustup and Android NDK 27.3.13750724 using `tools/wheels/build.sh /absolute/output/wheelhouse`. Run `python3 tools/wheels/package.py /absolute/output/wheelhouse /absolute/output/parseh-android-wheels-cp312.zip` to create its archive and adjacent `.sha256`. Publish both. The zip contains wheels at its top level and `models/postag.zip` and `models/spacy_ontonotes.zip` in `models/`. Record the native wheel versions, source revisions, hashes and supported ABIs. Set repository variables `ANDROID_WHEELS_URL` and `ANDROID_WHEELS_SHA256` to the versioned HTTPS asset and its SHA-256. CI verifies the archive before passing its local directory to Gradle. In Actions → **Android app**, select **release** with an empty Parseh commit field, or push an `android-*` release tag. For a development acceptance run, select **development** and supply a public 40-character Parseh commit. If no wheel asset is configured, the development workflow builds the native dependencies from the pinned sources. [Android app workflow](../.github/workflows/app.yml)
2. The release workflow builds two unsigned APKs from independent clean checkouts with separate Gradle output directories. Both jobs set `SOURCE_DATE_EPOCH=0` to select hash-based Python bytecode and `PYTHONHASHSEED=0` to keep compilation deterministic. Timestamp-based `.pyc` headers can differ between checkouts. Each job checks its nested upstream zip against the lock, then CI runs `cmp` on the two APKs. Check the **Compare unsigned release builds** and **Installed app** jobs before taking the `unsigned-primary` artifact for signing. Record the Android commit, upstream digest, package ID `io.parseh.app`, version code, APK size and SHA-256. Investigate any difference. CI checks both APK ZIP alignment and ELF load-segment alignment, including Python extension libraries inside Chaquopy assets. Run the installed APK on a 16 KB device as well. [Android page-size guide](https://developer.android.com/guide/practices/page-sizes)
3. Run the phone and tablet acceptance tests on the release inputs. Include rotation while editing, split screen, process death and draft recovery, the share inbox while open and closed, backup export and restore, and pairing, bidirectional sync and job completion against a fresh computer install. Record Android and WebView versions with the playback result.
4. Test an **in-place update** on a disposable install containing a studio draft, study history, media, pairings and a pending shared file. Interrupt the update while installing its writable tree and reopen it. Verify the data and stable installation identity survive, the newest code runs, and removed program files are gone. The CI build also exercises interrupted extraction and data preservation with the updater embedded in the APK. The two release manifests identify shipped files. Keep user-created files anywhere in the tree, preserve collisions before replacing them, and complete or recover extraction before opening the server. The inbox lives outside the tree.

**Backups.** Use Parseh's Settings → Backups to save a backup outside app storage and restore it in a fresh install. Include a large backup in the test so the save exercises the streaming `saveUrl` path. Android's cloud backup has a 25 MB limit per app. The shell stores the writable tree, inbox and installation identity in private `noBackupFilesDir` and excludes app data from cloud backup and device transfer. Check the manifest and backup rules on both sides of Android 12. Some manufacturers still transfer data between devices when `allowBackup="false"` alone is set. Clearing storage or uninstalling removes the person's local copy. A development APK uses a debug signing certificate. Export a Parseh backup before replacing that install with the owner-signed release and restore it afterward. [Android Auto Backup](https://developer.android.com/identity/data/autobackup)

## Sign and publish the APK

1. **Once, on the owner's machine**, generate the app signing key outside all repositories and CI. The directory for the example below must already exist and be accessible only to the owner. Let `keytool` prompt for secrets. Keep encrypted copies of the keystore in two separately recoverable places and keep the credentials in the owner's password manager. Verify recovery by opening a backup with `keytool -list -v` and recording the public SHA-256 certificate fingerprint. Losing the only usable signing key before Play enrollment prevents updating the installed APK and requires a new app identity. [Android app signing](https://developer.android.com/studio/publish/app-signing)

   ```sh
   keytool -genkeypair -keystore /private/path/parseh-signing.p12 -storetype PKCS12 \
     -alias parseh -keyalg RSA -keysize 4096 -validity 36500
   ```

2. Download the unsigned CI APK that passed comparison. With Android SDK Build Tools on the path, verify its alignment, sign it locally and check the output. In this example the CI artifact has been saved as `unsigned.apk`. Compare the printed **certificate** fingerprint with the owner's recorded value. The final checksum identifies the **file** distributed to users. [Android APK signer](https://developer.android.com/tools/apksigner) · [ZIP alignment](https://developer.android.com/tools/zipalign)

   ```sh
   apk=parseh-a0.7.1-1.apk
   zipalign -c -P 16 4 unsigned.apk
   apksigner sign --ks /private/path/parseh-signing.p12 --ks-key-alias parseh --out "$apk" unsigned.apk
   apksigner verify --verbose --print-certs "$apk"
   sha256sum "$apk" > "$apk.sha256"
   ```

3. The owner tests that signed APK on his phones. Create the Android repository's release from the tested commit and attach the signed APK and its checksum. Next to the binary, link the matching shell and Parseh sources, build instructions, native dependency sources and notices. The shell is GPL-3.0-or-later. PyMuPDF and MuPDF are available from Artifex under AGPL or commercial terms. For an open-source build include their AGPL text and corresponding source for both, including native build changes. GPLv3 section 13 covers combining GPLv3 and AGPLv3 software. Include the notices and source or redistribution terms for the actual HEIF codecs, cryptography, segmentation models and other wheel contents. Check the licence of each model before including its weights. Publish when the complete download and its source links are ready. [GPLv3 sections 6 and 13](https://www.gnu.org/licenses/gpl-3.0.html) · [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [Artifex licensing](https://artifex.com/licensing)
4. In `parseh-io/parseh-io.github.io`, update the downloads page and its mobile detection in `assets/site.js`. Give Android phones and tablets the versioned APK and checksum links. Other phones can still use a computer through the browser. After the site is live, download from the public Android link, verify the signed bytes against the release checksum and open the page on an Android phone. [Parseh downloads](https://parseh.io/downloads/)

## Verification and Google Play

Rules checked **28 November 2026**. Recheck Google's rollout and fees when registering and again before publishing.

- On 30 September 2026 verification began for participating stores in Brazil, Indonesia, Singapore and Thailand. Google's 19 November update says expansion begins in January 2027 with seven distributors and will gradually reach all installation sources on certified devices. This matters for the APK downloaded from parseh.io. [November rollout announcement](https://developer.android.com/blog/posts/android-developer-verification-2027)
- For public distribution, the owner can verify through Play Console, including apps distributed outside Play, or register for full distribution in Android Developer Console for a one-time US$25. The owner supplies identity documents, registers `io.parseh.app` and supplies the signing certificate's SHA-256. An existing package can require a signed proof-of-ownership APK. [Console choices and fee](https://support.google.com/android-developer-console/answer/16604405) · [Package registration](https://developer.android.com/developer-verification/guides/android-developer-console)
- For Play, the personal account currently has a one-time US$25 fee, identity checks and verification of access to a real Android device. Submit an Android App Bundle. Configure Play App Signing with the **existing website signing key** and use a separate upload key for the AAB so updates from either channel can retain app data. [Play registration](https://support.google.com/googleplay/android-developer/answer/6112435) · [Device verification](https://support.google.com/googleplay/android-developer/answer/14316361) · [Play App Signing](https://developer.android.com/studio/publish/app-signing)
- For personal accounts created after 13 November 2023, at least **12 testers** must stay opted in continuously for the preceding **14 days** before the owner can apply for production access. Keep feedback from the closed test for that application. [Google Play testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465)

## Needed from Parseh

The release lane needs publication of the tested version's workflow zip and its checksum. The upstream release manifest, archive builder and release workflow already provide the required packaging information.

Before pinning a release, repeat Markdown import from the system picker and the first-job notification refusal on an unrelated page. In the a0.7.1 development build, a visibility-triggered draft restore sometimes discarded the chosen Markdown file. On an unrelated page, Parseh could also acknowledge job completion before displaying the result there. Both findings concern the upstream mobile pages. [Android validation and upstream findings](validation.md)
