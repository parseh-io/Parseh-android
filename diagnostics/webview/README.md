# Android WebView playback check

Run from the Android repository with a **disposable** Android device or emulator, its screen unlocked, internet access, Python 3.12+, a JDK 17+ and Android SDK platform-tools, build-tools and a platform installed. The host Python must be able to start the Parseh checkout’s server.

```sh
python3 diagnostics/webview/run.py ../Parseh --sdk "$ANDROID_HOME" --serial emulator-5554
```

The command creates a temporary working tree from the checkout’s committed HEAD, starts its unmodified app-mode server with a fresh key, and adds one synthetic library record for the video from YouTube’s IFrame API example. Pass `--video VIDEO_ID` to check another embeddable video. ADB reverse makes the real mobile player available at `http://127.0.0.1:<port>/youtube/v/<id>/` inside the emulator. The network requests to YouTube come from Android itself. [YouTube IFrame API sample](https://developers.google.com/youtube/iframe_api_reference)

The temporary test APK uses the production package name because WebView’s YouTube integration can report the embedding app’s identity. The script refuses a target with Parseh already installed. It signs the probe with a disposable test key. The probe sets the launch cookie before loading the page and leaves the default WebView referrer, user agent, media gesture and certificate handling intact. Android instrumentation taps the embedded video’s play button and reads the upstream `ParsehPlayer` handle. A pass requires the expected app-mode YouTube page, an actual playing state and at least one second of advancing media time. The output includes the Parseh commit, WebView version, player message and relevant network errors. The process exits nonzero on failure and removes its APK, port mapping and temporary server tree.

## Observed on 28 November 2026

**Passed.** The Google APIs x86_64 emulator on Android 16 (API 36) used Android System WebView `com.google.android.webview 133.0.6943.137`. Parseh a0.7.1 at commit `9855e77e8525eee1b885130705508a612de84bd7` served the player at `http://127.0.0.1:36739/youtube/v/M7lc1UVf-VE/`. After the Android tap, Parseh reported YouTube playing, and the observed playhead advanced from 0.240 to 1.603 seconds. The player displayed no error and WebView reported no transport error. The earlier run tapped the dock and produced a thumbnail and one playing sample at 0.476 seconds before its timeout. Media advancement was measured in the frame-tap run.
