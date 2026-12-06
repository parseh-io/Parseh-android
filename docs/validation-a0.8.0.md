# Android validation for a0.8.0 (5)

Build 5 pins the published Parseh a0.8.0: release commit `bf395e7c50134d9983fe48e78a253702c918c6a9`, zip SHA-256 `ae8339386dddcb9c12e7d392cd43b483d0a6f24b6c2ab43cfcac1e3a52c89ebc`, matching GitHub's sidecar and `parseh.lock`. The local tag `android-a0.8.0-5` identifies Android commit `e2fd467d80a2363a48bed362653ad60f5062944f`. The wheelhouse stayed at wheels-cp312-1. Development ran first on a provisional archive of Parseh commit `8d0a4be7`; between it and the release only two of Parseh's test files, its docs and its guide changed.

## Final release check

On 6 December 2026, `tools/release-check.sh android-a0.8.0-5` ran against the published pin, with `PARSEH_CHECK_PORTS="5620 5622"`, from 13:19 to 14:55 UTC. Every check passed on the first attempt; `record.json` names the commit and the unsigned APK.

| Item | Result |
|---|---|
| Unsigned release APK | SHA-256 `a3a31cc666a673d88fe92a87bc128e55e3b0850a81513e9400b985fd92c515ca` |
| Host checks | Unit tests, interrupted private-tree update, payload against the release checksum, 16 KB zip and ELF alignment, release identity: pass |
| Pixel 7 upright | Pass |
| Pixel Tablet upright | Pass |
| Pixel Tablet sideways | Pass |
| Pixel 7 sideways | Pass |

## The provisional pass

### Release check

[Provisional command](releasing.md#check-an-unpublished-archive) with ports 5620 and 5622. The passing record is `build/release-check/provisional-android-a0.8.0-5/record.json`, finished at 08:32:07 UTC. It cannot qualify an APK for owner signing.

| Check | Result |
|---|---|
| Unsigned, non-debuggable provisional APK | SHA-256 `460189e328614f187ab1711c6a6d6fcb4ac455585f26881b7fb036f48a97fc3d` |
| Host | Eight unit tests, interrupted upgrade, archive checksum, 16 KiB ZIP and ELF alignment (226 libraries), package and build identity passed |
| Pixel 7 upright | Passed, including the JobScheduler timeout |
| Pixel 7 sideways | Passed on adb retry, notifications denied, export recovery included |
| Pixel Tablet upright and sideways | Both passed |

Each cell started with a fresh Android 16 Google APIs x86-64 image (API 36), emulator 37.3.10, software graphics, Android System WebView 133.0.6943.137. The smoke check used its own disposable certificate. The debug APK drove the WebView checks against a temporary computer unpacked from the same payload, reached through adb reverse.

## What ran in every cell

- [words-device](../tests/android/words_device.py) saw the device refuse a build, the pack card alone, Pair a computer, an unanswered computer after a cold launch and its offer on reconnection. It fetched a thin Italian–English pack, saw the few-sentences message, then a replacement by sync, one received and a settlement row. It toggled the bank, opened ⓘ, copied into a deck and obtained a real machine reading for an untranslated sentence. The schedule and deck reached the partner. The reading was absent from both checked stores and sync journals. The Italian translator was staged as data from a disposable upstream model download (`PARSEH_TEST_MT`).
- [sync-device](../tests/android/sync_device.py) verified both delete scopes and initial focus on Cancel, an edit surviving deletion, Look at the difference, newest edit winning and Put this device’s back restoring the replaced text under Settled by sync. The computer lists Paired devices and Android shows Your computers. Two pulls of one document each in the same session gave two received.
- [launch-device](../tests/android/launch_device.py) held fresh responses in DevTools and verified faded, previous content on the hub, Words and a pair, Settings, Devices and Decks. Actions on cached partner, pair and deck cards were inert. The same documents refreshed without inheriting reachability, offline or syncing status. The LaTeX cache repair followed the launch sync and page requests.
- [shell](../tests/android/acceptance.py), [imports](../tests/android/imports.py) and words-device checked for one visible bar on the pages visited, with titles and gear on Words. The sampled title, reading and primary control met 4.5:1 in light, sepia and dark. Dark Check and Next measured 7.77:1. The dark Check also passed during a touch.
- [locked-sync](../tests/android/locked_sync.py) checked 36 files after 203 seconds locked, a separate fetch, an upload, an engine kill with exact-offset recovery, idle lock, reboot recovery and a 40 MiB hourly transfer after removal from recents (682–690 seconds). Android stopped the upright phone's worker at 615 seconds and its retry completed. The full suite, stays-alive, responsive, answers and work-cards passed. On the sideways phone, export-recovery completed both a server download and a Blob after process death in the save sheet.

## First tap after a cold launch

The synthetic shelf held six books (548/244/27/4/1/2 chunks, 820 MiB of simulated narration), 27 videos, 172 documents and decks of 1,700, 1,500 and 240 exercises. Each door had been visited once to populate the last-known data. Each measurement began with a separate force-stop and reopen, then one touch. Times are **first contentful paint / populated list observed**, in milliseconds from the touch.

| Emulator | Books | Videos | Decks | Words |
|---|---:|---:|---:|---:|
| Pixel 7 upright | 452 / 506 | 435 / 459 | 462 / 572 | 386 / 414 |
| Pixel 7 sideways | 419 / 455 | 390 / 423 | 408 / 460 | 408 / 430 |
| Pixel Tablet upright | 399 / 464 | 451 / 479 | 426 / 471 | 437 / 455 |
| Pixel Tablet sideways | 389 / 421 | 398 / 414 | 385 / 426 | 371 / 399 |

The unresponsive Books tap reported on a0.7.5 did not recur. An earlier development run immediately after loading the shelf, before priming all doors, took 1.43 s for Books and 3.72 s for Words to show their lists. Both first taps registered. The table covers returning launches with cached data.

## Reruns and limits

- During setup, adb could finish sending the synthetic shelf before extraction finished. The test now waits for the remote tar exit and checks the counts. It waits for Android to persist the hub before force-stopping.
- An earlier rehearsal at `d6e7383` failed both upright upload lock assertions and timed out starting the disposable partners during heavy host disk stalls. The next tag added chunk timing to the failure report. The full rerun used private memory-backed directories under `~/.cache/parseh-android-a080` for temporary data and AVDs, with unchanged lock and timing checks.
- On the sideways phone adb disconnected 352 ms after the upload request, breaking the reverse connection. The reboot check accounted for a separate, expected disconnect. Only that phone cell needed `--retry --provisional`. Its original logs remain in `cells/attempt-1/`.
- No confirmed Parseh defect or Android runtime workaround. No release key was used. The final check above covers the published archive and the release variant. Still unverified are the build's reproducibility on GitHub (the signing script compares it), the owner's ARM64 phone, a signed in-place upgrade and a real computer over Wi-Fi.
