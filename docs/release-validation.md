# Android acceptance for a0.7.1 (1)

The installed-app tests on 28 November 2026 used the public Parseh a0.7.1 release. The runner installed a debug-signed copy so it could drive Android System WebView. The computer partner ran the archive extracted from that same APK in a temporary directory. The import fixtures came from the release commit, `099b601f1afdf94b34455942bbe91f82ef6f208f`.

| Tested artifact | Bytes | SHA-256 |
|---|---:|---|
| Final debug APK, with the offline Chinese segmentation model | 178,131,935 | `9554d2b07b4238239f69c5c2de89c78ad985897ee9736b79760fe26418ba7085` |
| Initial debug APK, which also carried the optional part-of-speech model | 219,556,253 | `c6706f8bfe0fa696a16910d983e1aad8dbf180e04b3537a8ea54150d433d3f5d` |
| Bundled `assets/parseh.zip` | 23,447,619 | `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff` |

Both emulators ran the Google APIs x86_64 Android 36 image with System WebView 133.0.6943.137. The Pixel 7 profile used 1080 × 2400 pixels at 420 dpi. The Pixel Tablet profile used 2560 × 1600 pixels at 320 dpi.

The browser checks open the mobile hub, shelves, add flows, studio prompt, exercises, Review later, licences, the guide and each section listed by the installed Settings page. They follow the books and videos redirects, try the browser installation and offline-library links, and open browser-only URLs directly. Content checks use imported fixtures to open the book reader, note editors, studio document, exercise editor, study and cram views, film player and video channel. [Android acceptance runner](../tests/android/acceptance.py) · [Content tests](../tests/android/imports.py)

## Installed release results

The final APK opened the keyed hub in all four phone/tablet and portrait/landscape combinations. Each preserved a draft through rotation, split screen, process reclamation and APK replacement. The sideways tablet also imported all four content types, opened the imported channel, paired with the computer, synced documents both ways, fetched and removed heavy content, and received a notification after a headless WorkManager job. Its microphone returned audio and its camera produced a readable JPEG.

The initial tablet and final upright phone runs reproduced an intermittent failure when importing Markdown. The system picker returned the file, then the released document page rejected it inside `sendFile` while looking up its first pending upload. Other runs imported the same file, inserted a photo and saved the document. [Upstream observations](validation.md)

The emulator's default software graphics setting used Vulkan. Two local emulator processes crashed during video checks. The acceptance workflow now selects the software renderer explicitly and disables Vulkan. Local reruns with that configuration played the imported film and continued to paired sync.

## Computer recording and transcription

From the mobile Add video page, the phone sent a 19-second YouTube video to an isolated computer running the same release. Chrome recorded it and Whisper large-v3-turbo transcribed it on a GeForce GTX 1650. The phone received four captions and 36 timed words, added the video to its shelf and opened it in the mobile player. The test checks recognizable speech. [Live Android job test and reproduction command](../tests/android/youtube_job.py)

The phone also sent a five-second MP4 selected in Android's Downloads picker. Whisper returned one caption and 16 timed words. The phone added the film to its shelf and opened it. [Local MP4 job test](../tests/android/youtube_job.py)
