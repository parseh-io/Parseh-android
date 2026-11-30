# Android validation for a0.7.2 (3)

Tested on 30 November 2026 on local disposable Android 16 (API 36, x86-64) emulators, the runner's `parseh_release_phone` (Pixel 7) and `parseh_release_tablet` (Pixel Tablet). These are local runs before tagging. The tag's CI matrix and the owner's phone test still decide publication. [Release procedure](releasing.md)

| Input | Value |
|---|---|
| Parseh release | a0.7.2, commit `b86235163f01da00a075c742970d66b257785e22`, zip SHA-256 `8b3c7bfbb72f94c7ee24c487b72748f71a06deaca193815ea5c5cd3d5778749d`, matching GitHub's sidecar and `parseh.lock` |
| Release payload | `tools/payload.py --variant release` staged the same bytes |
| Debug APK used for the runs | 178,189,863 bytes, SHA-256 `c2f32ca57e42a51b1a0e387fec61b5a4aa5687b35334474200f5f612bebd4d53`, `versionCode 3`, `a0.7.2 (3)` |
| Local unsigned release APK | 177,160,553 bytes, SHA-256 `76a21d7c8a986fef627495beeaa7c55ad5e9848cadd4e89b9bfcef73f7cb24fc`; CI's two clean builds are the reference |

Both APKs carry the pinned zip byte for byte. The shell no longer contains the a0.7.1 observer or fallbacks: readiness uses `GET /__ready`, the foreground service follows `GET /__work`, and the first-job notification prompt follows `parseh:job-sent`.

| Cell | Checks | Result |
|---|---|---|
| Phone upright | Shell (keyed server, rotation and split screen, process death, in-place update); paired (two-way documents, light shelf fetch, first-job permission from `parseh:job-sent`, headless job and its notification); engine killed after 2 MiB of a locked fetch, resumed at that offset | Pass |
| Phone sideways, notifications denied | Screen-lock first sync (36 files, 204.7 s locked), single-file fetch, device upload; shares; shell; Markdown import | Pass |
| Tablet sideways | Screen-lock first sync, fetch and upload; screen-on case; shares | Pass. One earlier run stopped when `adb shell dumpsys power` returned 1 during the upload; the rerun passed. |
| Tablet upright | Paired; screen-on case, fetch and upload; Markdown import (the cell waived for build 1) | Pass; Markdown import passed in four of four runs |

Example ongoing notifications: “Parseh is syncing with bruno-kubuntu · Receiving lock-book-00 · 1 of 12 · 1.0 MiB of 4.0 MiB”, “Parseh is fetching a file from bruno-kubuntu · Receiving lock-individual-file · 1 of 1”, and with the app on screen the page's own line, “The first sync brings everything this device keeps (1 video). Receiving visible-film · 1 of 1”.

Not covered locally: the hourly worker's long run, a 16 KB page-size device and the signed APK on a real phone. The tag's CI matrix and the owner's phone test cover them.
