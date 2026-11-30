# Android validation for a0.7.2 (3)

Build 3 pins Parseh a0.7.2: commit `b86235163f01da00a075c742970d66b257785e22`, zip SHA-256 `8b3c7bfbb72f94c7ee24c487b72748f71a06deaca193815ea5c5cd3d5778749d`, matching GitHub's sidecar and `parseh.lock`. The shell has no a0.7.1 observer or fallbacks left. Readiness uses `GET /__ready`, the foreground service follows `GET /__work`, and the first-job notification prompt follows `parseh:job-sent`.

## Release check

On 30 November 2026, `tools/release-check.sh android-a0.7.2-3` ran on the owner's machine against tag commit `213258df39900530ce1d994b1e49af987b65fc21`. [Release procedure](releasing.md)

| Item | Result |
|---|---|
| Unsigned release APK | SHA-256 `64a0a78876713d7f458b98fe30dbb176ac2a973afa73f88148aa61acb7db7c38`, byte for byte the APK GitHub built for the draft (run 46427545639) |
| Host checks | Unit tests, interrupted-update replay, payload against `parseh.lock`, 16 KB zip and ELF alignment (226 libraries), release identity: pass |
| Pixel 7 upright, with the hourly worker's JobScheduler timeout | Pass (second attempt) |
| Pixel 7 sideways, notifications refused, with export recovery | Pass |
| Pixel Tablet upright | Pass (second attempt) |
| Pixel Tablet sideways | Pass |

Each cell ran on a freshly wiped Android 16 (API 36, x86-64) emulator. It cold-started the production variant, then ran the screen-lock checks: first sync of 36 files over about 205 s locked, single-file fetch, device upload, engine kill and resume, idle lock and the 40 MiB hourly transfer. Then it ran the full suite: shell, shares, bridge, backups, book/Markdown/deck/film/channel imports, pairing, two-way sync, jobs and platform checks. The phone and the tablet ran at the same time.

In the first attempt, both upright cells lost their adb connection to the emulator 26 seconds apart, during the film import. Everything before that had passed, including the hourly transfer. After the drop, the film import, channel import and computer integration could not reach the WebView. The device log showed no crash or memory kill, and the device carried on normally. Both cells passed completely in the `--retry` run, with no adb loss.

Example ongoing notifications: “Parseh is syncing with bruno-kubuntu · Receiving lock-book-00 · 1 of 12 · 1.0 MiB of 4.0 MiB”, “Parseh is fetching a file from bruno-kubuntu · Receiving lock-individual-file · 1 of 1”, and with the app on screen the page's own line, “The first sync brings everything this device keeps (1 video). Receiving visible-film · 1 of 1”.

The Markdown import on the upright tablet, waived for build 1, passed in the release check and in four of four earlier development runs. Still to do before publishing: the owner's install of the signed APK on a real phone.
