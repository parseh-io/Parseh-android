# Android acceptance for a0.7.1 (1)

The installed-app tests on 28 November 2026 used the public Parseh a0.7.1 release. The runner installed a debug-signed copy so it could drive Android System WebView. The computer partner ran the archive extracted from that same APK in a temporary directory. The import fixtures came from the release commit, `099b601f1afdf94b34455942bbe91f82ef6f208f`.

| Tested artifact | Bytes | SHA-256 |
|---|---:|---|
| Tagged debug APK | 178,131,855 | `fba6803ad2a0dbbbe0cd9c05bd73abdd0ef937d3de6fecd0e4250805a77734a5` |
| Tagged unsigned release APK, identical in two independent local builds | 177,103,009 | `a345f163ef166945d39a3ae5fc1a664438add661237314f4013e7b7ab2a49343` |
| Pre-tag matrix debug APK, with the offline Chinese segmentation model | 178,131,935 | `9554d2b07b4238239f69c5c2de89c78ad985897ee9736b79760fe26418ba7085` |
| Initial debug APK, which also carried the optional part-of-speech model | 219,556,253 | `c6706f8bfe0fa696a16910d983e1aad8dbf180e04b3537a8ea54150d433d3f5d` |
| Bundled `assets/parseh.zip` | 23,447,619 | `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff` |

Both device profiles ran the Google APIs x86_64 Android 36 image with System WebView 133.0.6943.137. The Pixel 7 profile used 1080 × 2400 pixels at 420 dpi. The Pixel Tablet profile used 2560 × 1600 pixels at 320 dpi.

The browser checks open the mobile hub, shelves, add flows, studio prompt, exercises, Review later, licences, the guide and each section listed by the installed Settings page. They follow the books and videos redirects, try the browser installation and offline-library links, and open browser-only URLs directly. Content checks use imported fixtures to open the book reader, note editors, studio document, exercise editor, study and cram views, film player and video channel. [Android acceptance runner](../tests/android/acceptance.py) · [Content tests](../tests/android/imports.py)

## Installed release results

**Release decision.** The owner published build 1 on 28 November 2026. [Published APK](https://github.com/parseh-io/Parseh-android/releases/tag/android-a0.7.1-1) The last GitHub run verified the original APK artifacts. Both Pixel 7 orientations and the sideways Pixel Tablet passed the complete suite. The upright Pixel Tablet passed backup restore, native fullscreen, remote rendering and notification, but the released Parseh Markdown page lost a selected file during draft restoration. The publication check therefore withheld its acceptance record. On 28 November 2026 the owner waived that one cell for build 1 and accepted the Markdown issue as known. The fix is due in Parseh a0.7.2. The waiver names this tag, the unsigned digest, the retest run and the single cell. The other three cells must still pass in the newest retest. [Release waiver](https://github.com/parseh-io/Parseh-android/blob/android-a0.7.1-2/.github/release-waivers.json) (removed once Parseh a0.7.2 shipped the fix) [Final four-device run](https://github.com/parseh-io/Parseh-android/actions/runs/46174476760) · [Upright tablet result](https://github.com/parseh-io/Parseh-android/actions/runs/46174476760/job/141070047935) · [Upstream findings](validation.md)

The Android tag `android-a0.7.1-1` identifies commit `a318d5f1bf9f02ad90bcb36dcee3875bf4499c38`. The tagged unsigned APK passed ZIP and ELF alignment checks for all 226 native libraries. Replaying a storage upgrade preserved the user's data. [Android tag](https://github.com/parseh-io/parseh-android/tree/android-a0.7.1-1)

GitHub built the tagged unsigned APK twice, compared the builds successfully and prepared a signing draft. All four installed-device jobs failed in that first run. The first retest verified the original candidate artifacts and passed the sideways phone and tablet jobs. Both upright jobs failed, so the retest did not issue an accepted-candidate record. [Tag build](https://github.com/parseh-io/parseh-android/actions/runs/46168999959) · [First artifact retest](https://github.com/parseh-io/parseh-android/actions/runs/46170114010)

A second retest used Android SystemUI’s split-screen exit and the original tagged artifacts. The upright phone passed all checks. The sideways tablet failed Markdown import after the system picker returned its file. Both the upright tablet and sideways phone passed the player’s fullscreen and Back controls, then timed out in the separate synthetic WebView fullscreen exit. These failures kept the publication gate closed. [Second artifact retest](https://github.com/parseh-io/Parseh-android/actions/runs/46170720747)

On a local API 36 phone, Android's first-use **Viewing full screen** tutorial took input focus after the actual video entered fullscreen. Pressing Back while the tutorial held focus left the video fullscreen. After tapping **Got it**, a single Back closed the native custom view, restored the WebView and kept the film open. The tagged APK passed with a fresh tutorial and on the next visit. The revised test verifies the native container, focused Android window and video's DOM state. [Android fullscreen acceptance](../tests/android/platform_doors.py)

The next hosted run passed both phone jobs. The upright tablet timed out waiting for the backup picker to return. The sideways tablet's system tutorial vanished before the test could press its confirmation. On the tagged tablet, restoring the exact backup succeeded both with an immediate picker result and with Android's explicit **Select** action. The native fullscreen test also passed after checking which window held input focus. [Hosted phone and tablet results](https://github.com/parseh-io/Parseh-android/actions/runs/46172924924)

Each of the four local configurations opened the keyed hub and preserved the editor draft through rotation, split screen, process reclamation and APK replacement.

The hosted sideways phone exposed a test that tried to leave split screen by relaunching Parseh. The revised test asks Android SystemUI to exit split screen with the editor's original task on top. On the tagged APK, upright and sideways Pixel 7 runs retained the task ID, WebView document marker and edited text, and regained a larger visible viewport. [Android SystemUI split-screen command](https://android.googlesource.com/platform/frameworks/base/+/fc990b40b47dc6df666f56c1b080a8a1f991a372/libs/WindowManager/Shell/src/com/android/wm/shell/splitscreen/SplitScreenShellCommandHandler.java)

| Device | Local installed-app result |
|---|---|
| Pixel 7 upright | The pre-tag matrix APK passed the combined suite except for the intermittent Markdown import. A focused retry imported the same file, added a photograph and saved the edited document. |
| Pixel 7 sideways | The tagged debug APK passed the complete combined suite, including five content fixtures, two-way sync, fetch and removal, and the first-job notification refusal. The picker test swiped within the list, clear of the system Home gesture. A separate run passed both exports after process death in the save sheet and verified the shared file in an independent app. |
| Pixel Tablet upright | The pre-tag matrix APK passed the complete combined suite, including notification grant, delivery and tap destination. |
| Pixel Tablet sideways | The tagged debug APK passed content imports, channel navigation, paired sync, heavy-file fetch and removal, background jobs and notification, microphone recording and camera capture. A separate tagged run passed local film playback, native fullscreen, themes, keyboard resizing and recovery after engine reclamation. Local emulator failures affected the combined run and focused teardown. |

Both phone orientations and the initial tablet run reproduced an intermittent failure when importing Markdown. The system picker returned the file, then the released document page rejected it inside `sendFile` while looking up its first pending upload. When the phone declined notification permission, the completed job appeared in **Settings → Work sent to a computer** after reopening. The unrelated Books page acknowledged the completion without a visible activity indicator. [Upstream observations](validation.md)

Two local emulator processes crashed during video checks with Vulkan enabled. The acceptance workflow now selects software graphics explicitly and disables Vulkan. A tagged sideways tablet run with that setting still lost the emulator process after the camera check. On a fresh tablet using host OpenGL, the tagged APK passed the focused camera, microphone, player, native fullscreen, appearance, keyboard and engine recovery assertions. ADB disconnected during cleanup before it could uninstall the test APK.

## Computer recording and transcription

From the mobile Add video page, the phone sent a 19-second YouTube video to an isolated computer running the same release. Chrome recorded it and Whisper large-v3-turbo transcribed it on a GeForce GTX 1650. The phone received four captions and 36 timed words, added the video to its shelf and opened it in the mobile player. The test checks recognizable speech. [Live Android job test and reproduction command](../tests/android/youtube_job.py)

The phone also sent a five-second MP4 selected in Android's Downloads picker. Whisper returned one caption and 16 timed words. The phone added the film to its shelf and opened it. [Local MP4 job test](../tests/android/youtube_job.py)
