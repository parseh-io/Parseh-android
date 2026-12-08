# Android validation for a0.8.2 (7)

Build 7 pins the published Parseh a0.8.2: release commit `816124343efd140a0c27af5138f3f2105c2be2f9`, zip SHA-256 `5b64467abe94a2d1c36e9c58cfb7d20e74bb1741237f39d7473d302947733f47`, matching GitHub's sidecar and `parseh.lock`. The published zip is byte for byte the archive the release was prepared from. The local tag `android-a0.8.2-7` identifies Android commit `efd9c6b22e9a55060ca05dabcda0746cce099bd1`. The wheelhouse stayed at wheels-cp312-1.

No Android build was released on a0.8.1. Build 6 pinned it (`efede7bd…41251`), and the suite fixes below were made for it. The owner set it aside before its last cell passed, and build 7 is the next release.

## Final release check

On 8 December 2026, `tools/release-check.sh android-a0.8.2-7` ran against the published pin, with `PARSEH_CHECK_PORTS="5620 5622"`. It started at 04:51 UTC, and `--retry` of two cells finished at 06:54 UTC. `record.json` names the commit and the unsigned APK.

| Item | Result |
|---|---|
| Unsigned release APK | SHA-256 `a1152a58d5b5f3604d44c7355f6aaaab14e9f2c6bbd0a301ebcd7bdceef68b30` |
| Host checks | Unit tests, interrupted private-tree update, payload against the release checksum, 16 KB zip and ELF alignment, release identity: pass |
| Pixel Tablet upright | Pass |
| Pixel 7 sideways | Pass, notifications denied, export recovery included |
| Pixel 7 upright | Pass on retry |
| Pixel Tablet sideways | Pass on retry |

Each cell started with a fresh Android 16 Google APIs x86-64 image (API 36), emulator 37.3.10, software graphics, Android System WebView 133.0.6943.137. The smoke check used its own disposable certificate. The debug APK drove the WebView checks against a temporary computer unpacked from the same payload, reached through adb reverse. The first attempt's logs of the two retried cells remain in `cells/attempt-1/`.

## What changed in the suites

Parseh a0.8.1 and a0.8.2 changed three things the device suites saw. Each change follows Parseh's own documents. None of them works around a Parseh fault.

- **The pairing question (a0.8.1).** A device's first pairing with a computer now asks "What comes onto this device?" and, unanswered, takes nothing of the library (Parseh `docs/sync.md`, "Choosing what a device holds", decision 1). `pair_partner` answers Everything through `/m/holds/api/mode`, as the pairing sheet's second button does.
- **The delete box (a0.8.1).** A device's box offers only Delete on every device and Cancel, and points to Where it is → Leave on <computer> for making room (decision 13). sync-device checks those two buttons, the pointer line and Cancel's initial focus.
- **Deleting the practice pack (a0.8.2), a new check.** words-device opens Delete the practice pack… and expects a sheet with Keep it and Delete it. After Delete it, it waits for the toast "The practice pack is deleted: 111 KB freed." and checks:
  - the pack file is gone;
  - the word's progress (`words/it-en/schedule/forno.json`) is unchanged byte for byte;
  - Get it from the computer is offered again;
  - a sync does not bring the pack back;
  - getting the pack again brings it back with the progress still unchanged.

  It passed in all four cells.
- **The idle lock** now waits for the previous recovery sync to end before it locks. On a0.8.1 that sync's tail could still show its card a few seconds after the recovery returned.

## What ran in every cell

- [words-device](../tests/android/words_device.py) saw the device refuse a build, Pair a computer, an unanswered computer after a cold launch and its offer on reconnection. It fetched a thin Italian–English pack, then saw a replacement arrive by sync with one received and a settlement row. It toggled the bank, opened ⓘ and copied into a deck. A real machine reading appeared for an untranslated sentence. The schedule and deck reached the partner, and the reading was absent from both stores and sync journals. Then came the pack deletion above.
- [sync-device](../tests/android/sync_device.py) checked the delete box, an edit surviving deletion, Look at the difference, newest edit winning and Put this device’s back. It checked Paired devices on the computer and Your computers on Android, and two pulls in one session giving two received.
- [launch-device](../tests/android/launch_device.py) checked last-known then live content on the hub, Words, Settings, Devices and Decks, inert cached actions and the LaTeX cache repair after the launch sync.
- [locked-sync](../tests/android/locked_sync.py) checked 36 files after 204 seconds locked. It also covered a separate fetch, an upload, an engine kill with exact-offset recovery, the idle lock and reboot recovery. A 40 MiB hourly transfer after removal from recents completed in 682–687 seconds. On the sideways tablet Android ran the worker twice. The full suite, stays-alive, responsive, answers and work-cards passed.

## First tap after a cold launch

The synthetic shelf and method are those of [a0.8.0](validation-a0.8.0.md#first-tap-after-a-cold-launch). Times are **first contentful paint / populated list observed**, in milliseconds from the touch.

| Emulator | Books | Videos | Decks | Words |
|---|---:|---:|---:|---:|
| Pixel 7 upright | 388 / 424 | 409 / 441 | 398 / 437 | 384 / 408 |
| Pixel 7 sideways | 404 / 438 | 403 / 427 | 407 / 412 | 411 / 421 |
| Pixel Tablet upright | 367 / 386 | 382 / 413 | 397 / 426 | 395 / 411 |
| Pixel Tablet sideways | 385 / 408 | 378 / 407 | 403 / 440 | 391 / 397 |

## Earlier attempts and limits

The records of each attempt remain under `build/release-check/`.

**Build 6 (a0.8.1)**
- At `f8a7748`, all four cells failed on the unanswered pairing question.
- At `dcde910`, both upright cells passed. The sideways phone lost adb, and the sideways tablet failed the idle lock.
- At `ec15761`, three cells passed. The sideways phone lost adb again, and its retry was stopped when build 6 was set aside.
- A provisional pass before a0.8.1 was published (APK `367a331e…`) passed the host checks. Its cells were stopped when the release came out.

**Build 7 (a0.8.2)**
- At `fae4da8`, three cells failed in the new deletion check, on a test bug. `adb exec-out` does not pass on the exit status of the command it runs, so a missing pack read as `cat`'s complaint. The deletion itself had worked. The fourth cell failed to install the smoke-test APK and adb gave no reason.
- At `efd9c6b` (the tag), the upright phone's first locked-sync run timed out waiting for the first page to load. The sideways tablet's upload notification was caught mid-update with no text. Both cells passed on `--retry` of the same commit.

**Limits**
- No confirmed Parseh defect or Android runtime workaround.
- No release key was used.
- Still unverified: the build's reproducibility on GitHub (the signing script compares it), the owner's ARM64 phone, a signed in-place upgrade and a real computer over Wi-Fi.
