# Android WebView playback check

Run from the Android repository with a **disposable** Android device or emulator, its screen unlocked, internet access, Python 3.12+, a JDK 17+ and Android SDK platform-tools, build-tools and a platform installed. The host Python must be able to start the Parseh checkout’s server.

```sh
python3 diagnostics/webview/run.py ../Parseh --sdk "$ANDROID_HOME" --serial emulator-5554
```

The command creates a temporary tree at the checkout’s committed HEAD, starts its app-mode server with a fresh key, and adds a library record for each test video. The defaults are YouTube’s IFrame API example (`M7lc1UVf-VE`) and Blender Studio’s *Spring* (`WhWc3b3KhnY`). YouTube's oEmbed endpoint supplies a normal iframe for *Spring*. To choose different videos, repeat `--video VIDEO_ID`. ADB reverse takes the real mobile page to `http://127.0.0.1:<port>/youtube/v/<id>/` in the emulator. YouTube receives the Android WebView’s own network requests. [YouTube IFrame API example](https://developers.google.com/youtube/iframe_api_reference) · [YouTube’s embed metadata for Spring](https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DWhWc3b3KhnY&format=json)

The probe uses the production package name because WebView can report the embedding app’s identity to YouTube. The script requires a disposable target with Parseh uninstalled. It uses a temporary signing key, installs the launch cookie and retains Android’s default WebView referrer, user agent, gesture and certificate handling. It performs one Android touch in each video’s iframe and reads the upstream `ParsehPlayer` handle. Every result includes the upstream player state and notice, WebView version, tap status and any WebView transport error. The probe removes its APK, port mapping and temporary server tree when it finishes.

| Per-video result | Required observation |
|---|---|
| PASS | The keyed app-mode page exposes a ready YouTube player, Android taps the iframe, and media time advances by at least one second while playing. |
| REFUSED | After the tap, the ready player shows Parseh’s message for YouTube embedding errors 101 or 150, with no observed WebView transport error. |
| FAIL | Playback never advances and the explicit refusal above is absent, or instrumentation fails. |

The runner checks every requested video. The overall check requires at least one PASS and zero FAIL results. Two refusals leave the playback requirement unverified. GitHub lists each video’s result in its job summary and retains the detailed report even for a failed diagnostic. [YouTube player error codes](https://developers.google.com/youtube/iframe_api_reference#onError)


## Observed on 28 November 2026

**Passed.** The Google APIs x86_64 emulator on Android 16 (API 36) used Android System WebView `com.google.android.webview 133.0.6943.137`. Parseh a0.7.1 at commit `9855e77e8525eee1b885130705508a612de84bd7` served the player at `http://127.0.0.1:36739/youtube/v/M7lc1UVf-VE/`. After the Android tap, Parseh reported YouTube playing, and the observed playhead advanced from 0.240 to 1.603 seconds. The player displayed no error and WebView reported no transport error. The earlier run tapped the dock and produced a thumbnail and one playing sample at 0.476 seconds before its timeout. Media advancement was measured in the frame-tap run.


**Hosted refusal on the released version.** On GitHub’s phone and tablet emulators, Parseh a0.7.1 at `099b601f1afdf94b34455942bbe91f82ef6f208f` loaded the same IFrame API video using WebView 133.0.6943.137. Both runs reached the ready player and tapped the iframe. Time stayed at zero and the upstream page reported that the video’s owner disallows playback outside YouTube. The WebView transport-error field was empty. The probes captured the same provider message on both devices. The individual YouTube error code was unavailable. [Hosted phone report](https://github.com/parseh-io/Parseh-android/actions/runs/46169204718/job/141053527655) · [Hosted tablet report](https://github.com/parseh-io/Parseh-android/actions/runs/46169204718/job/141053527710)


**Local check on the released version.** With the same Parseh release and WebView 133.0.6943.137 on a local API 36 tablet, the IFrame API sample advanced from 0.345 to 1.386 seconds. *Spring* stayed paused at zero without a player notice or reported transport error in that run. When tested individually using `--video WhWc3b3KhnY`, *Spring* advanced from 0.223 to 1.502 seconds following one tap. A second two-video run passed on both, with the IFrame API sample advancing from 0.294 to 1.745 seconds and *Spring* from 0.191 to 1.676 seconds.
