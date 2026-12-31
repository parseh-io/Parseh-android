# The app's translator

From Parseh a0.8.3 the app runs OPUS-MT's large translation models on the device. Parseh offers them as *OPUS-MT's large translation models* on the device's **Settings → Reading help**: English to and from Persian, Arabic, Turkish, German, French, Spanish, Italian, Chinese and Hindi, and Catalan from and into English. A person gets a model there, as any other download, and a reader's machine reading then comes from it. Parseh gets the files, lists them and removes them; the app only runs them. The contract is Parseh's `docs/app.md`, "The app's translator". [Parseh's contract](https://github.com/parseh-io/Parseh/blob/main/docs/app.md)

## What the page is given

`window.ParsehApp.translator` is there in every app from build 8. Each call answers a Promise:

- `about()` answers `{engine: "onnxruntime", version: "1.32.0", kinds: ["marian"]}` at once, without starting anything.
- `load(model, spec)` loads one model ahead of its first sentence and answers `true`.
- `translate(model, spec, texts)` answers one string per text, in order, and `""` for an empty text. It loads the model first if it is not loaded.
- `unload()` lets the model go.

`model` is the model's folder relative to Parseh's home on the device, such as `mt/opusmt/opus-mt-roa-en`. The app reads the files there itself, so they never cross the bridge. It refuses a folder outside `mt/`. `spec` is the model's facts for one direction, built by Parseh's `lib/getopusmt.py` from the model's `meta.json`. The app refuses a spec that lacks one of the 26 keys `docs/app.md` lists, that names a file outside the model's folder, or that does not bar the pad and unknown ids.

A failure rejects with an `Error` whose `message` is a sentence a person can read and whose `code` is one of these:

- `memory`: the device lacks the free memory to load the model, and nothing is loaded. Android stopping the translator's process for memory also answers `memory`.
- `files`: a file of the model is missing or cannot be read.
- `runtime`: anything else, such as a spec the app cannot use or the process stopping for another reason.

Parseh's page writes the failure in its log and asks the next installed translator.

## How it works

- **A process of its own.** `TranslatorService` runs in `:translator`, so a model's memory is never the page's or the engine's. Android can take that process back without closing the page. `Translator` in the activity's process binds it on the first call and lets it go when the page's WebView ends or after `unload()`.
- **One call at a time.** Calls wait in order on a thread of their own, never on the main thread. A long list of sentences goes in parts of at most 32 sentences and 48,000 characters, so each binder call stays small. A part is not started for a page that has since gone.
- **One model in memory.** The model loads on first use. Loading another lets the first go. The model also goes on `unload()`, on Android's memory signal (`onTrimMemory` from `RUNNING_LOW`, `onLowMemory`), when nothing binds the process, and after 10 minutes unused.
- **Memory asked first.** Before a load the service compares Android's free memory, less its low-memory threshold, with twice the size of the model's two `.onnx` files. The emulator's measured peak was 1.77–1.85 times and the computer's up to 1.97 times. If the memory is not there, the load is refused with `memory` and nothing is loaded.
- **A process that ended while idle.** When Android has ended the translator's process between two sentences, the next call reaches the process Android starts again. Only a call that was running when the process ended fails.

## Encoding and decoding

Everything is in `app/src/main/java/io/parseh/app/mt/`, in plain Java apart from ONNX Runtime's own API.

- **SentencePiece** (`SentencePiece.java`) reads the model's own `.spm` file. It applies the normaliser's precompiled character map, the dummy prefix and the removal of extra spaces. It finds the best unigram path, merging a run of unknown characters or, with byte fallback, cutting it into `<0xXX>` pieces. It decodes pieces as the library's `decode_pieces` does. Its float sums are floats, as SentencePiece's are, so equal paths are broken the same way.
- **Encoding.** The target token's id goes first where the direction has one, then the pieces through `vocab.json` (an unknown piece becomes `unk_id`), then `eos_id`.
- **Marian's merged decoder** (`Marian.java`). Step 0 runs without the cache, on empty past key values. Every later step takes the last id and the past of the step before, with the encoder's past from step 0. At every step the barred ids are set to −inf, and so are the ids that would repeat an n-gram when `no_repeat_ngram` is above 0. One beam is greedy; more than one is beam search. Decoding stops at `eos_id` or at `min(max_len, floor(max_ratio × n) + max_extra)`. The text is the ids without pad, end and `>>xx<<` tokens, mapped back through `vocab.json` and joined by `target.spm`. Nothing is sampled.

Parseh a0.8.3 sends one beam and no n-gram bar. The beam search follows `tools/opusmt_reference.py`: log-probabilities summed, and a finished hypothesis scored by its sum over its length.

## Held to the reference

`tools/opusmt_reference.py` writes `app/src/test/resources/opusmt-reference.json` from SentencePiece 0.2.3 and ONNX Runtime 1.32's Python package. They are driven as `docs/app.md` says, on the converted models and with the spec Parseh's own `spec()` gives. Run it in a disposable environment made from `../Parseh-translator-models/requirements-check.txt`. The unit tests (`app/src/test/java/io/parseh/app/mt/TranslatorReferenceTest.java`, `./gradlew :app:testDebugUnitTest -PopusmtDist=<folder>`) check six things on the computer, with ONNX Runtime's Java package for the computer in place of the Android library:

- The pieces of 45 sentences in twelve languages through each of the 34 `.spm` files: 1,530 encodings. The cases include odd spaces, full-width forms, combining accents, the zero-width non-joiner, emoji and characters no model knows.
- 2,018 decodings, including byte pieces and control and unknown pieces.
- The input ids, the output ids and the text of 60 sentences in all 20 directions.
- Beam search and the n-gram bar on three models.
- The same answer every time, with one thread and with four.
- The refusals.

`tools/release-check.sh` runs these tests and refuses to go on if any is skipped. It finds the models at `../Parseh-translator-models/dist` or at `PARSEH_OPUSMT_DIST`. `python3 tools/opusmt_models.py FOLDER` gets the published files, those the app gets, into a folder.

ONNX Runtime's 8-bit kernels follow the processor, so a device's line can differ from the reference's by a word. The emulator offers AVX alone and wrote *I bambini stanno leggendo un libro in giardino.* where the computer, with AVX2 and VNNI, wrote *I bambini leggono un libro in giardino.* The tokens in and the decoding are the same. The device check compares the device with itself (the same line twice) and prints the reference's line beside it.

## The device check

`tests/android/translator_device.py --serial <emulator> --app <debug APK>` needs a fresh disposable emulator with internet access. It gets English → Italian (323 MB) from Hugging Face through the Reading help, with real touches on Get. It then checks:

- the Catalan direction of the same model with nothing to download;
- Parseh's seam for both directions, each line twice the same, and a text of several sentences;
- the three refusals by code: a spec without `vocab`, a model outside `mt/`, a folder not on the device;
- one model in memory when a second is asked for;
- Android's memory signal and `unload()` each letting the model go;
- a killed process starting again on the next call;
- a missing file answering `files`;
- too little memory answering `memory` as Parseh's page receives it (a debug-only file raises the factor);
- removal through the Reading help: Catalan first, whose files stay for Italian, then Italian.

It prints the load and each sentence's time and memory from the app's log. It is not part of the release check's cells, because it downloads from Hugging Face: run it before a release on a phone-sized and a small emulator.

## Size and licence

ONNX Runtime's official Android library `com.microsoft.onnxruntime:onnxruntime-android:1.32.0` comes from Maven Central, as the app's other Java libraries do. Its AAR's SHA-1 `e66a7eab2d1ce3118eb0cfb75ef190c2f4a83024` matches Maven Central's sidecar, and its SHA-256 is `8e8dbb412ed4939675a157702f0c1e3621b436a645af7f7244536ac20bfad628`. It is MIT-licensed. The APK carries its `LICENSE` and `ThirdPartyNotices.txt` from the `v1.32.0` tag under `assets/licenses/`. [Native sources and notices](native-sources.md#onnx-runtime)

The library adds `libonnxruntime.so` for the two ABIs the app ships, stored uncompressed as the app's other native libraries are: 36,307,784 bytes for arm64-v8a and 44,970,184 bytes for x86_64. With deflate they would be 13.7 MB and 16.4 MB. The models themselves are never in the APK: each is a download of 309–367 MB that Parseh fetches when a person asks for it.
