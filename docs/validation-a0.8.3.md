# Android validation for a0.8.3 (before the pin)

This build brings the app up to Parseh a0.8.3. It adds the app's translator, which runs OPUS-MT's large models with ONNX Runtime in a process of its own, and three device checks for what a0.8.3 asks of the app. Nothing is pinned yet. `parseh.lock` still names a0.8.2, the build number in `app/build.gradle.kts` is still 7, and there is no tag in this checkout. Every result below is from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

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
