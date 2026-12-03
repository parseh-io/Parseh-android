# Android validation for a0.7.5 (4)

Build 4 pins Parseh a0.7.5: release commit `b82d8c562d0d5ae85c132da44762ec390ecd83bc`, zip SHA-256 `03c6dc6df9bebc0cd8b71bda9b97340c3bc5383bedd41758740d8bae7676a207`, matching GitHub's sidecar and `parseh.lock`. No Android build was released on a0.7.3 or a0.7.4. The shell now leaves to Parseh what it once worked around: Parseh calls the `:build` process itself, takes the network at `POST /__network`, and says what work waits at `GET /__work/pending`. [Release procedure](releasing.md)

## Release check

On 3 December 2026, `tools/release-check.sh android-a0.7.5-4` ran on the owner's machine against tag commit `b22c6b08c88e94f1d453bc4049576ee3e35fa029`, with `PARSEH_CHECK_PORTS="5600 5602"` because another emulator held 5554.

| Item | Result |
|---|---|
| Unsigned release APK | SHA-256 `b542c4a819ac37d62957db3c0bfd7fa5ebcd6c83c3ad624cdf5fced4379d0d10` |
| Host checks | Unit tests, interrupted-update replay, payload against `parseh.lock`, 16 KB zip and ELF alignment (226 libraries), release identity: pass |
| Pixel 7 upright, with the hourly worker's JobScheduler timeout | Pass |
| Pixel 7 sideways, notifications refused, with export recovery | Pass |
| Pixel Tablet upright | Pass |
| Pixel Tablet sideways | Pass |

Each cell ran on a freshly wiped Android 16 (API 36, x86-64) emulator, on emulator 37.3.10 with software drawing, phone and tablet at the same time. Each cell cold-started the production variant and ran the screen-lock checks:

- the first sync of 36 files, about 205 s with the screen locked;
- a single-file fetch and a device upload;
- an engine kill, with the film resumed at the exact offset;
- the idle lock;
- a restart mid-fetch: Parseh resumed the fetch from boot and its record says `resumed`;
- the 40 MiB hourly transfer, after Parseh had first been opened and removed from recent apps at once (682–686 s with the screen off).

Then each cell ran the full suite: shell, shares, the bridge, backups, imports, pairing, two-way sync, jobs, platform checks, staying alive in the background, responsiveness, shared answers and work cards. Each cell's one `--- adb lost` line is the restart check's own reboot.

## What changed in the shell for build 4

- **Removed from recent apps is not a force stop.** Android 16 records the removal of a task as a "user requested" exit, and WorkManager took it for a force stop. At its next start it rescheduled every job, which stopped the hourly job that had just started the process, and Android then killed the unprotected sync. `ParsehApplication` now moves WorkManager's force-stop check past exits whose description ends in "remove task". A real force stop is still left for WorkManager to see. WorkManager's in-process scheduler is off, so work runs only as Android's jobs. Without the fix the hourly test lost its transfer at 30.5 s; with it the transfer completed. [Screen lock](screen-lock.md)
- **Pending work is asked when work begins,** as well as when it ends, so a restart in mid-fetch finds the record.

## Getting the check to pass

The first runs failed for reasons outside Parseh and the shell:

- **Emulator 37.2.13 crashed** in all three drawing modes:
  - software drawing (SwiftShader) during film playback;
  - the graphics card ("host"), in its graphics library when an app process ended;
  - in its network code, when three emulators shared one network daemon. The owner's own emulator on port 5554 went down with ours.

  On emulator 37.3.10, software drawing no longer crashes, and the release check now refuses an older emulator.
- **adb losing the emulator.** In two runs, a cell lost adb at its first sync while the emulator kept running, with nothing wrong in Android's log. The final run had no such loss.
- **Four timing gaps in the device checks**, each confirmed in the device log and fixed in the checks themselves:
  - The idle check removed Parseh just as the page's sync on waking began. It now waits for that work to end.
  - Stays-alive swiped on the recent-apps screen, which removed nothing on the tablet. It now removes the task by id, which Android records as the same "remove task".
  - On a sideways phone the shade clipped the card's "Close Parseh". The check now scrolls the shade and always closes it, since the open shade had taken the next check's Back.
  - The checks acted on changing screens: they tapped the card while it flipped between "syncing" and "ready", and asked for a photo in the 0.4 s before Parseh's page came back from the QR scanner. Both now wait for the screen to settle.

Still to do before publishing: the owner's install of the signed APK on a real phone.
