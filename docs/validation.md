# Android validation for a0.7.1 (1)

Tested on 28 November 2026 against the upstream development commit `9855e77e8525eee1b885130705508a612de84bd7`. Parseh's release builder produced a 23,447,480-byte payload with SHA-256 `49e92fb766ba8532eb2cd84348e5563e64774939d4fe4d406840b5760c86c9e7`. The published ZIP and its independent checks are recorded below.

| Local artifact | Bytes | SHA-256 |
|---|---:|---|
| `parseh-a0.7.1-1-development.apk` (debug signed) | 219,556,113 | `6071f8ecbccadbafc0333ec9d922c3f93e78fdfe04a1f6beac99108b05502b8c` |
| `parseh-android-wheels-cp312.zip` (33 wheels and two model archives) | 157,264,432 | `40dd7885416f60603f1f21c23c4ef0b14b8d1ce7442f7390ef6a9c7adca6132b` |

| Lane | Observed on Android |
|---|---|
| A · Embedding and launch | Chaquopy starts CPython 3.12 and the upstream app-mode server in a dedicated process. The hub opened after the keyed readiness check. Requests with a missing or wrong cookie returned HTTP 403. The mobile shelves, studio, exercises, Review later, add flows, Settings and licences opened. Parseh refused a browser-only settings page. Killing just the engine reopened Settings in the existing activity with a new working connection. |
| B · Playback and packages | The playback check preceded shell implementation. An Android tap started YouTube's IFrame API sample on the upstream mobile player, served over HTTP loopback. Android System WebView 133.0.6943.137 on API 36 reported playback advancing from 0.240 to 1.603 seconds. The package report covers both ABIs, desktop-to-Android wheel builds and device results. |
| C · Android bridge | Android's system picker returned multiple files. The save sheet wrote a Unicode blob and streamed a whole backup that restored a deleted studio document. The page copied to the system clipboard and pasted back. The microphone recorded audio through WebView, the QR scanner opened and cancelled, an external custom scheme returned to the example reader, and fullscreen video closed on Android back. The keyboard resized the editor. The system bar icons followed light, dark and sepia. A separate sender stayed in front during warm and cold shares. New, duplicate and refused files produced the expected messages. The cold share did not start Python and appeared in Review later at the next launch. |
| D · Sync and jobs | A second Parseh install from the same APK payload paired by its actual TLS payload. Documents travelled both ways. The phone held a media unit without its audio, fetched its audio, removed the local unit and fetched the computer's intact copy. The first sent job requested notification permission. With the app closed, Android ran the scheduled WorkManager worker, the paired computer rendered a LaTeX drawing, and the phone brought the result home. Tapping the system notification opened the jobs page. Parseh reported the job complete and the drawing available locally. |
| E · Storage and distribution | On-device checks covered rotation and dismissal of a sheet with Android back. After Android killed the app, reopening the editor recovered its draft. The installer test used the updater rules from the APK, interrupted a two-version update, and verified the retry preserved user files, modified program files, identity and pending inbox. The release verifier accepted a previously published archive and its checksum under a temporary test lock. The owner handles production signing and the final physical-device checks. |

On the tablet the system picker supplied a book bundle, Markdown file, photograph, deck archive, MP4 and subtitles. The upstream pages built and opened the book's reader, saved the picture into the document, created a vocabulary exercise in the imported deck and opened the local film. [Import checks](../tests/android/imports.py) · [Bridge and window checks](webview.md)

The combined Android runs also caught an intermittent Markdown import failure. The selected file reached the page after the activity resumed, then vanished from the page during upload. The published-release checks below reproduce this ordering.

The production activity also played YouTube from its own embedded Python server on Google's Android 16 x86-64 emulator with 16,384-byte pages. The playhead advanced from 0.097 to 1.189 seconds. The packaged Python probe passed on both 4 KiB and 16 KiB images, including identity/TLS, HEIC, PDF-to-SVG, Chinese segmentation and pinyin. The full two-ABI development APK passed Android's ZIP alignment check and the 16 KiB ELF check on all 226 native libraries. ARM64 runtime playback, real camera focus and recording quality remain for the owner's devices.

Two clean Gradle builds in separate project directories, using the same wheelhouse and hash-based Python bytecode, produced byte-for-byte identical development APKs. Android lint completed with zero errors. Killing the app while the system Save sheet was open still produced an intact Parseh settings zip and the exact bytes of a staged UTF-8 document in separate runs. An independent Android app received the correct shared file, filename, MIME type and caption through the system Sharesheet.

The final APK identified above passed both focused suites on the 16 KiB emulator. One covered the authenticated hub, browser-page refusal, split screen, rotation, back, process-death recovery and in-place update. The other covered pairing, two-way sync, media holding, a remotely rendered drawing, headless completion and the notification tap. These were local emulator runs. Hosted release CI uses the published upstream archive and the pinned wheelhouse.

The combined tablet run exercised all four import flows, backup/restore, external shares, paired sync and the refused-notification path. Its fullscreen assertion was corrected and the focused tablet run subsequently passed player and native fullscreen on the final build. During a combined sideways-phone run, the emulator stopped answering ADB, including system commands outside the app. After restarting the disposable phone, focused sideways checks on the final APK passed the ordinary ZIP download, outgoing Sharesheet with an independent recipient and return to Parseh, and importing Markdown with a photo and saving the edited document. The combined phone run did not complete the matrix.

When notification permission was refused, the headless worker left the completed job unseen. On reopening, the drawing was local and the completed job was visible in **Settings → Work sent to a computer**. A retained Books page can flash the upstream activity indicator. A fresh or long-closed Books page can acknowledge the news without showing an indication there.

The paired tests use a fresh Android installation and a temporary computer tree. To reproduce the hourly worker in minutes, the runner advances the clock on its disposable emulator, drives Android's JobScheduler and restores the clock. The computer runs real TeX. [Android acceptance runner](../tests/android/acceptance.py) · [Playback evidence](../diagnostics/webview/README.md) · [Native package report](embedding.md)

## Upstream checks against the published a0.7.1

On 28 November 2026 a disposable device tree ran the published ZIP in app mode on loopback. Its SHA-256 matched GitHub’s adjacent checksum, `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff`. The two page checks used Chromium 151.0.7922.34 with launcher-style bridge methods. [Parseh a0.7.1 release](https://github.com/parseh-io/Parseh/releases/tag/a0.7.1)

| Reproduction | Observed result in a0.7.1 |
|---|---|
| On the Markdown add page, return a selected file while a visibility-triggered draft read is outstanding. Deliver that draft response while the studio’s upload response is pending. | The page displayed `lesson.md` and “adding…”. The older draft then cleared the row. When the studio’s header response arrived, the page threw `Cannot read properties of undefined (reading 'filter')`. |
| Open Books as a fresh document with an unread drawing completion over 45 seconds old. Let the notification bridge report `{shown:false}`. | The bridge received the title and link. The page acknowledged the news, the unread list became empty, and Books showed no drawing title. The completed job remained available in Settings → Work sent to a computer. |
| Post a Review later file, then a duplicate. Queue a third file and open Review later before the receiver posts to `/__later/inbox`. | The first two replies identified Example Reader and reported one added and one ignored, respectively. The third file appeared in Review later, but the receiver’s reply contained an empty `files` list. Android then has only its generic success message. |

## Needs from Parseh

| Lane | Upstream dependency |
|---|---|
| A | The published a0.7.1 ZIP, checksum, first-install device flags and keyed launch satisfy the shell’s upstream requirements. |
| B | The Android wheels, model installation and WebView playback checks belong to this repository. Package-specific observations are in the embedding report. |
| C | Fix the Markdown picker/draft race described above in Parseh. An explicit signal when a job is first sent would also let Android request permission without polling. If a concurrent startup or page check consumes a share before the receiver's inbox request, Parseh retains refusals but discards successful files' counts. A short-lived per-filename receipt would let the receiver show the exact count then too. Today it shows “Shared with Review later” for a success in that race. |
| D | For a durable announcement on whichever page opens after notifications were refused, Parseh's foreground news handler needs to handle the bridge's `{shown: false}` result before acknowledging the news. The result itself remains in Settings. The existing calls-only sync, job runner and completion news work in the headless worker. |
| E | The upstream release supplies the archive and checksum required for Android release builds. Android signing and distribution belong to this repository and its owner. |

## Paired transcription on the published build

On 28 November 2026, local Android 16 (API 36, x86-64) emulators ran Parseh a0.7.1 (1). The debug APK had SHA-256 `c6706f8bfe0fa696a16910d983e1aad8dbf180e04b3537a8ea54150d433d3f5d` and carried the published ZIP pinned above. Each run paired the phone with a fresh desktop unpacked from that APK. The desktop used its own temporary settings, Chrome 157 and the real `large-v3-turbo` Whisper model on a GeForce GTX 1650. These results came from local runs. [Android transcription acceptance test](../tests/android/youtube_job.py)

| Source chosen in the mobile Add video page | Result on the phone |
|---|---|
| The public 19-second YouTube video *Me at the zoo*. Desktop Chrome recorded its tab audio. | Four captions and 36 timed words returned. The draft contained the exact returned transcript, including “elephant” and “cool”. The video was saved to the shelf and opened in the mobile player. |
| A five-second MP4 with generated English speech selected from Android Downloads. The phone sent the film to the computer. | One caption and 16 timed words returned. The draft included “library” and “blue”. The local film was saved to the shelf and opened in the mobile player. |

For reproduction, use a disposable emulator without Parseh installed and a host Python 3.12 with the Parseh desktop dependencies and `websockets`. Set `SERIAL` to the emulator serial, `APK` to the debug APK, and `STT` to a compatible Parseh `stt/` containing the runtime and model. Place `adb` on PATH and install Chrome. The second command creates the spoken fixture with FFmpeg's flite filter.

```sh
python tests/android/youtube_job.py --serial "$SERIAL" --app "$APK" --stt-root "$STT"
ffmpeg -f lavfi -i color=blue:s=128x96:r=10 \
  -f lavfi -i 'flite=voice=slt:text=The library on the corner has a blue door. The students read their books every afternoon.' \
  -shortest -c:v libx264 -pix_fmt yuv420p -c:a aac spoken.mp4
python tests/android/youtube_job.py --serial "$SERIAL" --app "$APK" --stt-root "$STT" \
  --film spoken.mp4 --expect library blue
```
