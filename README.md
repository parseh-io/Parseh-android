# Parseh for Android

Parseh runs on the phone or tablet. Its mobile pages, studio, exercises, readers, sync protocol and job handling all come from the same Parseh archive as the computer installation. Android supplies private storage, the embedded Python runtime, a WebView and access to the device. A paired computer running Parseh a0.7.1 or later can exchange material and do work the device sends. [Parseh](https://github.com/parseh-io/Parseh)

## Build a development APK

Use JDK 21, host Python 3.12, the Android SDK platform 37.0 and Build Tools 36.0.0. Set `JAVA_HOME` and `ANDROID_HOME` for the build machine. On an x86-64 Linux build host, build the native wheelhouse once, or unpack the verified wheelhouse for the version into `build/wheels`. The wheel build uses Android NDK 27.3.13750724 and Rust. [Native dependencies and build prerequisites](docs/embedding.md) · [Download the build 1 wheelhouse, checksum and sources](https://github.com/parseh-io/Parseh-android/releases/tag/wheels-cp312-1)

```sh
tools/wheels/build.sh build/wheels
./gradlew :app:assembleDebug -PparsehCheckout="$(realpath ../Parseh)" \
    -PandroidWheels="$(realpath build/wheels)"
```

The debug APK is at `app/build/outputs/apk/debug/app-debug.apk`. It targets 64-bit ARM devices and x86-64 emulators running Android 8 or later with a WebView that supports document-start scripts. For a quicker shell-only development cycle, omit `-PandroidWheels`. That build includes Python, cryptography and Pillow and omits HEIC, PDF figures and offline Chinese segmentation. If the host Python interpreter has another name, pass `-PbuildPython=/path/to/python3.12`.

Use the checkout that contains the app-mode contract. Its own `lib/release.py` selects what goes into the payload. The Android build includes tracked working-tree edits through a disposable checkout. Stage a newly created Parseh source file to include it. Development outputs stay under the Android build directories. The source checkout and the owner's installed data stay out of the APK apart from files selected by Parseh's own release builder.

The release build verifies the published Parseh archive against its published checksum and the digest in [parseh.lock](parseh.lock). Build 15 pins Parseh a0.8.10. Before an upstream version is published, use the [provisional check](docs/releasing.md#check-an-unpublished-archive). Tagging an Android version prepares a candidate. The owner signs it locally and publishes the same APK in a separate step. [Release procedure](docs/releasing.md)

## Running on Android

The launcher waits for the keyed server in the app's private `:engine` process before opening the mobile hub. It keeps the loopback port when available so Web Storage and drafts survive a process restart. All content and settings are writable in private storage. An APK update applies the upstream release manifest to shipped files and preserves the person's shelves, sync identity and inbox. Use **Settings → Backups** to save a copy outside the app before clearing storage or uninstalling.

Android back asks the page to close its active sheet before navigating history. Pages draw their bars and themes. The shell uses the current page colour to select light or dark system icons and resizes the page for the keyboard. The native bridge is available only to the top-level document on the running server's origin.

Opening Parseh requests a sync. An ongoing notification names the computer during a transfer and opens **Your computers** when tapped. A screen lock keeps the transfer running within Android’s background limits. Returning to a live engine keeps the open page. **Settings** controls hourly Wi-Fi, hourly any-network and open-only sync. The periodic worker binds the same engine, calls Parseh's sync and job routines, posts finished-job notifications and releases the server. Android's share receiver accepts Review later exchange files while a different app stays in front.

From build 8 the app runs OPUS-MT's large translation models on the device with ONNX Runtime, in a process of its own. Parseh gets, lists and removes the models on **Settings → Reading help**, and the app reads them from Parseh's tree. [The app's translator](docs/translator.md)

## Verification

Run the payload tests with `python3 -B -m unittest discover -s tests -v`. The translator's Java is held to SentencePiece's and ONNX Runtime's own answers by `./gradlew :app:testDebugUnitTest -PopusmtDist=<folder>`, the folder `python3 tools/opusmt_models.py <folder>` fills. `tests/android/translator_device.py` gets a real model from Hugging Face on an emulator through Parseh's Settings page and checks the translator there. The Android acceptance suite runs on disposable emulators with a second installed sender app and a temporary computer installation extracted from the tested APK. The playback check drives the real upstream player in the app's own player WebView and reports the Referer YouTube received. Before a release, `tools/release-check.sh <tag>` runs everything locally on four fresh emulators. GitHub only builds the tagged APK, and signing requires it to match the checked build. [Release procedure](docs/releasing.md) [Screen-lock checks for build 2](docs/screen-lock.md) · [Validation results by lane](docs/validation.md) · [a0.8.3](docs/validation-a0.8.3.md) · [a0.8.4](docs/validation-a0.8.4.md) · [a0.8.5](docs/validation-a0.8.5.md) · [Bridge and window behaviour](docs/webview.md) · [Acceptance runner](tests/android/acceptance.py) · [Release check](tools/release-check.sh)

The Android shell is licensed under GPL-3.0-or-later. Bundled dependencies carry their respective licenses. [License](LICENSE)
