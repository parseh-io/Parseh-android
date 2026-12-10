# Player underlay check

The smallest proof of the app's own YouTube player, before the shell and the door are changed. Two WebViews are stacked. On top, a page from a loopback server leaves a see-through box. Underneath, a self-contained player page is loaded with `loadDataWithBaseURL("https://" + packageName.lowercase() + "/", …)`, so YouTube's embed request carries the app's ID as its Referer. A container gives each gesture to one WebView when the finger goes down: the player if the point is in the box and not under something the page draws, otherwise the top page.

Run from the Android repository with a **disposable** emulator or device, its screen unlocked, internet access, Python 3.12+, a JDK 17+ and the Android SDK's platform-tools, build-tools and a platform:

```sh
python3 diagnostics/player-underlay/run.py --sdk "$ANDROID_HOME" --serial emulator-5554 [--video ID] [--shots DIR]
```

The script builds a test-only APK with the production package name `io.parseh.app` and a temporary key, and refuses a target where that package is installed. It serves `top.html` from the host through ADB reverse and reads both WebViews through the DevTools protocol, which only this test APK enables. It then asks the player page for two resources on the app's host, loads the player, taps the box's centre with `adb shell input tap`, samples the player's state and time, taps the page's own button over the box, and prints the Referer of the embed request as DevTools and `shouldInterceptRequest` report it. It removes the APK and the port mappings when it finishes. `RESULT PASS` means the time advanced by at least one second after the tap. The APK and these files are never part of the app's Gradle build.

## Observed on 10 December 2026

Google APIs x86_64 emulator, Android 16 (API 36), Android System WebView `com.google.android.webview 133.0.6943.137`, YouTube's IFrame API sample `M7lc1UVf-VE`.

- **The picture through the box.** Before the tap the thumbnail and YouTube's play button showed through the top page's transparent box. The player WebView was laid out at 1082 × 609 px (413 × 232 CSS px).
- **A tap starts the player.** The container routed the tap at (541, 598) to the player. The state went 5 → 3 → 1 and the time advanced 0.073 → 3.308 s in 3.3 s. A tap on the page's own button over the box reached the top page (its counter went to 1), and the player kept playing.
- **The Referer.** DevTools `Network.requestWillBeSentExtraInfo` for `https://www.youtube.com/embed/M7lc1UVf-VE?…` had `referer: https://io.parseh.app/` (policy `strict-origin-when-cross-origin`) and `x-requested-with: io.parseh.app`. `shouldInterceptRequest` reported the same Referer. The IFrame API added `origin=https%3A%2F%2Fio.parseh.app` and `forigin=https%3A%2F%2Fio.parseh.app%2F` to the embed address. No loopback address appeared in the player WebView's requests.
- **The app's host stays in the app.** The WebView asked for `https://io.parseh.app/favicon.ico` by itself as soon as the page loaded. `shouldInterceptRequest` saw it, and a page `fetch` and an image on that host, and answered each with 404 in the app.
