# Android validation for a0.8.3

This build brings the app up to Parseh a0.8.3. It adds the app's translator, which runs OPUS-MT's large models with ONNX Runtime in a process of its own, and three device checks for what a0.8.3 asks of the app. Build 8 pins the published Parseh a0.8.3 (see [The pin](#the-pin-build-8)). The sections before it record the checks of the unpublished candidates. Every result below is from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

## The pin (build 8)

Build 8 pins the published Parseh a0.8.3: release commit `3a80ba1db340f299aba85dce466b667ddd42953b`, zip SHA-256 `61f00453632c97865cdad5bb62b3fcac67bfe03fded96d872e6999224fd373e3`. The zip was fetched from the release's assets with curl, passed `sha256sum --check --strict` against GitHub's sidecar, and holds `VERSION` a0.8.3. The same digest is in `parseh.lock`. Its `.parseh-release.json` names the release commit. `tools/payload.py --variant release` verified the sidecar against the lock and staged the zip. The build number in `app/build.gradle.kts` is 8, and the local tag is `android-a0.8.3-8`. The wheelhouse stayed at wheels-cp312-1.

### Build 8's release check

`tools/release-check.sh android-a0.8.3-8` ran on the tag's commit `a5be1e264ac40b9c71507a5ba23e5890ee80deb0`, from 21:36 to 23:57 UTC on 12 December 2026. Its record is `build/release-check/android-a0.8.3-8/record.json`.

| Item | Result |
|---|---|
| Unsigned release APK | 260,341,205 bytes, SHA-256 `bcb3e51d1e2fe34d478d15a6d95f012f8006fd6b049aaa277329f8e348f690e2` |
| Debug APK | SHA-256 `03926a245d6a414590eb193c95df35e942c6803e0de2d20cc4f80d1745b6ac70` |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against `parseh.lock`, 16 KB zip alignment, 16 KB ELF alignment, release identity: pass |
| Pixel 7 upright | Pass on the second attempt |
| Pixel Tablet upright | Pass |
| Pixel 7 sideways | Pass, notifications denied, export recovery included |
| Pixel Tablet sideways | Pass |

On the phone's first upright attempt, adb lost the emulator during locked-sync, while the check waited for the screen to sleep (`--- adb lost emulator-5554 at 21:47:28Z`). The emulator log shows a graceful shutdown. `--retry` reran only that cell, and it passed. Every cell ran the two new checks, words-readings and words-after. The silent computer was given up at 30.5–30.8 s.

## The release candidate's check

On 12 December 2026, `tools/release-check.sh --provisional` checked Parseh's unpublished a0.8.3 archive. The archive was built with `lib/release.py build` at Parseh `76047c1c` (1,381 files, 24,926,727 bytes, SHA-256 `749b77392331e7ab67104927f0ee060ed23e1196fc43560c6aabdf222a94c498`). The check ran from a disposable clone of Android commit `a2279f85ed5a55b38e8a375704e0a3853f6f3e24`. That clone carried a local tag `android-a0.8.3-7`, so the identity check matched the unchanged build number. `tools/payload.py --variant debug --archive` accepted the same zip and checksum first. The check started at 03:26 UTC and finished at 05:02 UTC.

| Item | Result |
|---|---|
| Unsigned provisional APK | 260,294,077 bytes, SHA-256 `60e91e3ef66b899264a20b350c865f424642e72e4b49eb952a3a93312366e938`, the same in two builds |
| Debug APK | 261,387,696 bytes, SHA-256 `120c33ea1e7686216ba7d3fa071694e2403fefc6b55fbb45494b5ebf5f6140ff` |
| Host checks | Unit tests, the translator against the reference (6 of 6, none skipped), interrupted private-tree update, payload against the candidate's checksum, 16 KB zip alignment, 16 KB ELF alignment on 230 libraries, provisional identity: pass |
| Pixel 7 upright | Pass |
| Pixel Tablet upright | Pass |
| Pixel 7 sideways | Pass, notifications denied, export recovery included |
| Pixel Tablet sideways | Pass |

The same debug APK then passed the three new device checks below on a fresh Pixel 7 emulator with 4 GB of memory.

Before the candidate existed, the cells ran against Parseh's checkout at `028b12f7` through the development override. The upright phone passed every suite. On the sideways tablet, locked-sync's first run caught the upload notification mid-update with no text. Build 7 saw the same thing and passed on a retry. A rerun alone on a fresh tablet passed, and so did every other suite in that cell.

## The second candidate (Parseh 76520f6e)

On 12 December 2026 the check ran again, on Parseh's next candidate archive. It was built with `lib/release.py build` at Parseh `76520f6e`: 1,387 files, 24,973,969 bytes, SHA-256 `38b50daeef598c5cf15e96b620573cb00515c80d6feb72e61c92adf9912b2021`. Since `76047c1c` it brings:

- English → Chinese from the 2020 model;
- the looping-transcript retry;
- Words packs that carry the computer's machine readings;
- vulgar meanings hidden;
- the study page's help after the answer, with the `translate` job kind;
- exchange.sqlite in WAL, and sessions.json under its own lock.

`tools/payload.py --variant debug --archive` accepted the zip and its checksum. `tools/release-check.sh --provisional` then ran from a disposable clone of Android `ebcd3cd`, with a local tag `android-a0.8.3-7` as before. It started at 19:06 UTC and finished at 21:22 UTC.

| Item | Result |
|---|---|
| Unsigned provisional APK | 260,341,321 bytes, SHA-256 `b207ba7ca49cce0fa6120be45219817cd61aa0f603846c7ec81da6c817af9b0c`. A second build from another clone gave the same bytes. It is 47,244 bytes larger than the first candidate's. |
| Debug APK | 261,434,936 bytes, SHA-256 `f901cf84159cf433869b4875b3c77ac7b69f0762033ebd8a90d29d038e9a8853` |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against the candidate's checksum, 16 KB zip alignment, 16 KB ELF alignment, provisional identity: pass |
| Pixel 7 upright | Pass on the third attempt (see below) |
| Pixel Tablet upright | Pass on the second attempt |
| Pixel 7 sideways | Pass on the first attempt, notifications denied, export recovery included |
| Pixel Tablet sideways | Pass on the first attempt |

No attempt failed in a suite of Parseh's.

- **First attempt.** Both upright cells stopped in the release smoke test, before any suite. Both emulators had booted at the same moment. `uiautomator dump` returned success but wrote no file, so the script's `cat` failed.
- **Phone, second attempt.** The emulator was shut down from outside during locked-sync's first transfer, at 19:57:40 UTC. Its log shows a graceful shutdown, after which adb lost it.
- **`--retry`.** Each retry reran only the cells that had not passed.

**Device checks on the candidate's debug APK.** They ran on a fresh Pixel 7 emulator (4 GB, 4 cores) with the harness at this commit.

- **[words-readings](../tests/android/words_readings_device.py)** (new) passed:
  - **The pack.** The computer was unpacked from the APK's payload. Its fixture pack got three readings, written by the payload's own `lib/wordmachine.py`. The device got the pack through the real sync and Get.
  - **The pair page.** Its card said "… made by The device check's translator (CC0) on 12 Dec 2026, on the check's computer; they take 4 KB of it. … with no translator needed on this device", and offered no making.
  - **The press.** On *forno* it drew the stored line at once, with *Made by The device check's translator.* and the caution.
  - **The ⓘ sheet.** It said "Made on the check's computer when the pack was assembled, and kept in the pack".
  - **No translator.** No `/mt/api/translate` was asked, and the app's `:translator` process never started.
- **[words-after](../tests/android/words_after_device.py)** (new) passed. The device held the pack, the Italian dictionary and the corpus of Parseh's `tests/words_after_harness.py`, put into the app's private store. The computer was unpacked from the APK's payload and paired, with Accept jobs on. Its translator was a **stand-in**: Parseh's made-up `fixedline` (it runs on the server), registered by `PARSEH_TRANSLATORS`, because a real one would need a download. The app held no model of its own, so no *Translate it on this device* was drawn. Steps 1–6 of Parseh's proposed check:
  1. Before the answer there was no button, and nothing was asked of `dict`, `live-*` or `/mt/api/translate`.
  2. After a wrong answer, touched for real, the page showed *Translate it on bruno-kubuntu* at 48 px. Three real touches each brought the computer's line through a `translate` job, credited *Made by The made-up translator of the tests on bruno-kubuntu, when you asked.*, with its caution. Each line was there when the tap helper's 1 s ended (1.02–1.04 s).
  3. The device's `config/sync/jobs.json` held the three translate jobs, without the sentence or the line.
  4. A real touch on *dorme* drew *The dictionary — not a gloss*, *dormire*, *to sleep*. Below it came the two other sentences that hold it, the corpus credit and Add to my words…, with "From the dictionary on this device".
  5. With Accept jobs off on the computer, the page said "bruno-kubuntu does not accept jobs: turn on …" and drew no button for it.
  6. With the computer SIGSTOPped (silent), the page gave up at 30.8 s: "bruno-kubuntu did not answer in 30 seconds: … so the job was taken back."

  Not covered here, so still for the owner's phone:
  - a real computer translator (quickmt), following the hand-over's steps 1 and 3;
  - *Translate it on this device* with the app's own OPUS-MT model;
  - a phone that leaves Wi-Fi.
- **Rerun, all passed:**
  - words-device: its real machine reading included, and the pack deletion;
  - sync-device;
  - work-cards: a sync, a job sent to the computer and work on the device;
  - take-bar: *Take all 1 shown · 1 KB*, then the document taken with a real touch;
  - translator: English → Italian 323 MB from Hugging Face through the Reading help, sentences in 75–247 ms (963 ms for the one of 243 characters), peak 551 MB, every refusal, Remove;
  - word-models.

  The four cells also ran words-device, sync-device, work-cards and locked-sync on the candidate.
- No sync line dropped out the way Parseh's known red `test_sync_one_record` does ("B went idle once, at the end").

`tools/acceptance/run-cell.sh` now runs words-readings and words-after in every cell. They need no network. This run's cells did not include them, because the cells ran from `ebcd3cd`.

## The app's translator

`window.ParsehApp.translator` is Parseh's contract in `docs/app.md`, "The app's translator". [How it is built](translator.md)

**Against the reference, on the computer.** `./gradlew :app:testDebugUnitTest` ran the app's own Java with ONNX Runtime's Java package for the computer. It compared the results with SentencePiece 0.2.3 and ONNX Runtime 1.32 in Python, driven as `docs/app.md` says, on the 17 converted models of `Parseh-translator-models/dist`:

- 1,530 encodings and 2,018 decodings through the 34 `.spm` files gave the same pieces and the same text;
- 60 sentences in 20 directions gave the same input ids, output ids and text;
- beam search and the n-gram bar on three models gave the same output;
- the answer was the same with one thread and with four.

English → Chinese's model was replaced on 2026-12-12 by the owner's choice (`parseh/opus-mt-en-zh` at `ee03dd80…`, Helsinki-NLP's 2020 model, 150 MB). The reference was made again from the new files and the test passed again, 6 of 6: *The children are reading a book in the garden.* → 孩子们在花园里看书.

**On the device.** `tests/android/translator_device.py` ran with real touches on Parseh's own pages:

- **Getting a model.** Settings → Reading help got English → Italian from `parseh/opus-mt-deu_eng_fra_por_spa-itc` on Hugging Face: 323 MB in 19–51 s. English → Catalan then said "nothing to download: its files are on this device already". Remove took Catalan first, whose files stayed for Italian, and then Italian with its files.
- **Parseh's seam.** `ParsehMT.reading` answered every line with `opusmt`, the same line twice. A text of three sentences and a sentence of 243 characters came back whole.
- **Refusals.** A spec without `vocab` and a model outside `mt/` were refused with `runtime`. A folder not on the device and a missing decoder were refused with `files`. A load that needed more than the free memory was refused with `memory`, and Parseh's page received that code in `ParsehMT.failed`.
- **Memory.** One model was in memory at a time: a second one let the first go. Android's memory signal (`am send-trim-memory … RUNNING_LOW`) and `unload()` each let the model go.
- **A killed process.** After `kill -9` of `:translator`, the next sentence started it again and gave the same line.

**How fast and how much.** The emulator had 4 cores and 4 GB. Loading the model (305 MB of files) took 0.6–0.9 s with 4 threads. A sentence of 46 characters took 110–250 ms, and the sentence of 243 characters (52 ids) took 530–570 ms. The translator's process held about 500 MB while the model was loaded, with a peak of 540–566 MB, 1.77–1.85 times the files. The app therefore asks for twice the files' size before it loads. On a 2 GB emulator the first attempt, with a factor of 2.1, was refused at 673 MB needed against 650 MB free. With the factor of 2.0 the whole check passed there, at the same peak.

**One line differed from the reference.** The emulator wrote *I bambini stanno leggendo un libro in giardino.* where the reference wrote *I bambini leggono un libro in giardino.* The other three lines were the same word for word. The input ids and the decoding are the ones the computer checks. The difference comes from ONNX Runtime's 8-bit kernels, which follow the processor: the emulator offers AVX alone, and the reference's computer AVX2 and VNNI. The device check therefore holds a device to itself and prints the reference's line beside its own.

## What else Parseh a0.8.3 asks of the app

- **Remove for Chinese's word models (S1).** `tests/android/word_models_device.py` passed on the candidate. Settings → Reading help showed *Word models ✓ 35 MB* with Remove. Remove took the files away, a cold start of the app did not put them back, and Get brought back 35 MB from pkuseg. Before Parseh `5bea54ee` the row counted pkuseg's part-of-speech model too, which the app does not carry. It then offered only Get · 76 MB, and Remove was out of reach. That was mended in Parseh, and the app needed no change.
- **The take bar.** `tests/android/take_bar_device.py` paired a computer unpacked from the APK's payload and chose what the device holds. The studio's bar showed *On <computer> · 1*, *1 document · 1 on <computer>* and *Take all 1 shown · 1 KB*. A real touch on the card's Take, then on the sheet's *Take · 1 KB*, brought the document onto the device. Settings → What this device holds drew its own bar.
- **The video door's player** (`ParsehApp.player`) was built before this round. [The player](webview.md#the-video-doors-player-parseh-a083)

## Size

The new library is `libonnxruntime.so`, stored uncompressed: 36,307,784 bytes for arm64-v8a and 44,970,184 bytes for x86_64. Build 7's unsigned release APK was 178,186,705 bytes, and this candidate's is 260,294,077 (+82.1 MB, +46 %). Deflated, the two libraries would be 13.7 MB and 16.4 MB. Two ways to make the APK smaller remain the owner's choice: compressed native libraries (smaller download, but Android then extracts them on install) or an arm64-only release APK (at least 45 MB less, the x86_64 translator library alone).

## Limits

- No release key was used. Signing, GitHub's build and a signed in-place upgrade from build 7 are still to come.
- Only a real phone can show:
  - the translator's memory and Android's low-memory behaviour on a real ARM64 device;
  - OPUS-MT's speed there (load time, sentences);
  - whether ARM's 8-bit kernels give the reference's line;
  - the WebView's real rendering of the Reading help and the take bar.
- The translator's device check downloads from Hugging Face, so it is not one of the release check's cells. Run it by hand before the release.
