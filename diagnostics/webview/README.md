# Android WebView playback check

Run from the Android repository with a **disposable** Android device or emulator, its screen unlocked, internet access, Python 3.12+ with `websockets`, and a debug APK of the app built against the Parseh checkout to test (README, *Build a development APK*):

```sh
./gradlew :app:assembleDebug -PparsehCheckout="$(realpath ../Parseh)"
python3 diagnostics/webview/run.py --app app/build/outputs/apk/debug/app-debug.apk --serial emulator-5554
```

**From Parseh a0.8.3 the check drives the real app path.** It installs the app, files a library record for each test video in the app's own Parseh tree (`run-as`, debug builds only), and opens the real video door at `/youtube/v/<id>/`. There the video plays in the app's own player, a WebView underneath the page that is loaded with the app's ID as its base URL (docs/webview.md). The check waits three seconds after the upstream `ParsehPlayer` handle is ready and taps the centre of the door's player box with a real Android touch. If the video is still at its start nine seconds later, it taps once more. It reads the handle through the debug WebView's DevTools and the app's debug log lines. The defaults are YouTube's IFrame API example (`M7lc1UVf-VE`) and Blender Studio's *Spring* (`WhWc3b3KhnY`). Repeat `--video VIDEO_ID` to choose others. The check refuses a target where `io.parseh.app` is installed, because the identity is significant to WebView and YouTube. It uninstalls the app when it finishes. Every result includes the upstream player state, whether the app's own player was used, the taps, the playhead, any transport error for YouTube's hosts, and **the Referer YouTube received** for the embed request, as `shouldInterceptRequest` reports it. [YouTube IFrame API example](https://developers.google.com/youtube/iframe_api_reference) · [YouTube's embed metadata for Spring](https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DWhWc3b3KhnY&format=json)

| Per-video result | Required observation |
|---|---|
| PASS | The app's page exposes a ready YouTube player, Android taps the player box, and media time advances by at least one second while playing. |
| REFUSED | After the tap, the ready player shows Parseh's message for YouTube embedding errors 101 or 150, with no observed WebView transport error. |
| FAIL | Playback never advances and the explicit refusal above is absent, or instrumentation fails. |

The runner checks every requested video. The overall check requires at least one PASS, zero FAIL, and `https://io.parseh.app/` as the Referer of every video. Two refusals leave the playback requirement unverified. GitHub lists each video's result in its job summary and retains the detailed report even for a failed diagnostic. [YouTube player error codes](https://developers.google.com/youtube/iframe_api_reference#onError)

The touch, navigation and channel checks of the same player are in the acceptance check `tests/android/app_player.py`.

## Observed on 10 December 2026, the app's own player

**Passed.** Google APIs x86_64 emulator, Android 16 (API 36), Android System WebView `com.google.android.webview 133.0.6943.137`, a debug APK built against Parseh a0.8.3 under development. Both defaults played after one tap. The IFrame API sample advanced from 0.285 to 1.719 seconds and *Spring* from 0.324 to 1.324 seconds. The Referer of both embed requests was `https://io.parseh.app/`, and no transport error was reported. An earlier version of the check tapped at the moment the handle became ready. The first video in each run played, and the second stayed at zero with no notice, whichever video came second. With the tap after three seconds both videos played. The older runs below used an APK of the check's own, whose player was embedded in the page on the loopback address.

## Observed on 28 November 2026

**Passed.** The Google APIs x86_64 emulator on Android 16 (API 36) used Android System WebView `com.google.android.webview 133.0.6943.137`. Parseh a0.7.1 at commit `9855e77e8525eee1b885130705508a612de84bd7` served the player at `http://127.0.0.1:36739/youtube/v/M7lc1UVf-VE/`. After the Android tap, Parseh reported YouTube playing, and the observed playhead advanced from 0.240 to 1.603 seconds. The player displayed no error and WebView reported no transport error. The earlier run tapped the dock and produced a thumbnail and one playing sample at 0.476 seconds before its timeout. Media advancement was measured in the frame-tap run.


**Hosted refusal on the released version.** On GitHub’s phone and tablet emulators, Parseh a0.7.1 at `099b601f1afdf94b34455942bbe91f82ef6f208f` loaded the same IFrame API video using WebView 133.0.6943.137. Both runs reached the ready player and tapped the iframe. Time stayed at zero and the upstream page reported that the video’s owner disallows playback outside YouTube. The WebView transport-error field was empty. The probes captured the same provider message on both devices. The individual YouTube error code was unavailable. [Hosted phone report](https://github.com/parseh-io/Parseh-android/actions/runs/46169204718/job/141053527655) · [Hosted tablet report](https://github.com/parseh-io/Parseh-android/actions/runs/46169204718/job/141053527710)


**Local check on the released version.** With the same Parseh release and WebView 133.0.6943.137 on a local API 36 tablet, the IFrame API sample advanced from 0.345 to 1.386 seconds. *Spring* stayed paused at zero without a player notice or reported transport error in that run. When tested individually using `--video WhWc3b3KhnY`, *Spring* advanced from 0.223 to 1.502 seconds following one tap. A second two-video run passed on both, with the IFrame API sample advancing from 0.294 to 1.745 seconds and *Spring* from 0.191 to 1.676 seconds.
