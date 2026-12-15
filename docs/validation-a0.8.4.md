# Android validation for a0.8.4

This round brings the app up to Parseh a0.8.4. It adds two device checks for what a0.8.4 asks of the app. Build 9 pins the published Parseh a0.8.4 (see [The pin](#the-pin-build-9)). The sections after it record the checks of the unpublished candidates. Every result below is from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

## The pin (build 9)

Build 9 pins the published Parseh a0.8.4: release commit `f90e8acdb7f322b43322fb7981f9b2e555190363`, zip SHA-256 `f39ce7b566db24f20160893188770a93dac91b717350b4f40fb9234fb68041eb`, 25,799,339 bytes. The zip was fetched from the release's assets with curl, passed `sha256sum --check --strict` against GitHub's sidecar, and holds `VERSION` a0.8.4. The same digest is in `parseh.lock`. Its `.parseh-release.json` names the release commit and 1,400 files. `tools/payload.py --variant release` verified the sidecar against the lock and staged the zip. Since rc2 (`ae4ff843`), Parseh's release commit changes only the release's date, in the changelog and the guide's What's new. The build number in `app/build.gradle.kts` is 9, and the local tag is `android-a0.8.4-9`. The wheelhouse stayed at wheels-cp312-1.

## The release check (build 9)

`tools/release-check.sh android-a0.8.4-9` ran in full on 15 December 2026, from 19:36 UTC, on the tagged commit `26c2721f4e370bdf1399aff2eeba9ca3563bb7f9`, with its emulators on ports 5564 and 5566 (`PARSEH_CHECK_PORTS`). One cell was lost to adb, and it alone was rerun with `--retry`, which finished at 22:05 UTC.

| Item | Result |
|---|---|
| Unsigned release APK | 261,166,689 bytes, SHA-256 `935b4dee011146afa832acf44a68d6a2375e8620e018f6053f56417ab39b9049` |
| Debug APK | 262,260,308 bytes, SHA-256 `c83f195159c53f32cd2c0d1e7df33bb036c5fc082fc57793ab0bd9956e19bf89` |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against the release checksum, 16 KB zip alignment, 16 KB ELF alignment, release identity: pass |
| Pixel 7 upright | Pass on `--retry`, 94 checks. The first attempt was lost to adb at 19:43:18 UTC in the locked individual fetch: `adb shell dumpsys power` exited 255, and the device log runs normally up to two seconds before. Its logs are in `cells/attempt-1/`. |
| Pixel Tablet upright | Pass, 94 checks |
| Pixel 7 sideways | Pass, 96 checks, notifications denied, export recovery included |
| Pixel Tablet sideways | Pass, 94 checks, launch-device with the mended wait included |
| `record.json` | Written: `result` pass, the commit above, the unsigned SHA-256 above, payload `f39ce7b5…` |

Every cell's device log has one `--- adb lost` line, after which the suites went on and passed, except the first phone upright attempt above. words-list measured every Words sheet's last buttons above the gesture bar in every cell: 877 against 891 and 374 against 388 on the phone, 1,234 against 1,248 and 754 against 768 on the tablet.

## The first candidate (a0.8.4-rc1)

Parseh built `parseh-a0.8.4-rc1.zip` with `lib/release.py build --tag a0.8.4-rc1` at commit `b1491b63fc7c58a1984773fde80f607fcc2c2a7a`, which was not pushed. The zip holds 1,398 files in 25,593,500 bytes, with SHA-256 `45bd3cb257bb8c43fee52b9d73aae2b4e717d6e839d443f6e7596888b3a6e9a5`. Its folder and manifest say `a0.8.4-rc1`, and its `VERSION` says `a0.8.4`.

**A rehearsal's zip.** `tools/payload.py` accepted only `parseh-aX.Y.Z.zip`, so it refused this one ("Expected parseh-aX.Y.Z.zip"). It now also accepts Parseh's rehearsal name `parseh-aX.Y.Z-rcN.zip`. The VERSION check is unchanged, and the manifest must name the rehearsal. Gradle names the APK for the version, `a0.8.4 (8)`, so the provisional identity check matches. A unit test was seen red on the old code, then green. The release variant is unchanged. With the change, `tools/payload.py --variant debug --archive` staged the zip byte for byte.

`tools/release-check.sh --provisional` ran on 15 December 2026 from 03:45 to 05:34 UTC. It ran from a disposable clone of Android `03bc6267cfe7c2dff3997b5c5661b5a72d3fba36`, which carried a local tag `android-a0.8.4-8` so that the identity check matched the unchanged build number. The checkout of the fixtures was a detached Parseh worktree at `b1491b63`.

| Item | Result |
|---|---|
| Unsigned provisional APK | 260,960,849 bytes, SHA-256 `f2d707095ac8b654a92fa075f0bcf052a9dc8bf1ddad397e8261d29b7e58fed1` (619,528 bytes larger than a0.8.3's second candidate) |
| Debug APK | 262,054,468 bytes, SHA-256 `4582e07d1fc880dd927abd58bc4b3c308d92e585972b36274eb8622d8ff053b7` |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against the candidate's checksum, 16 KB zip alignment, 16 KB ELF alignment, provisional identity: pass |
| Pixel 7 upright | Fail: words-list, Parseh's sheets under the gesture bar (below). 93 checks passed. |
| Pixel Tablet upright | Fail: the same. 93 passed. |
| Pixel 7 sideways | Fail: the same. 95 passed, notifications denied, export recovery included. |
| Pixel Tablet sideways | Fail: the same. 93 passed. |

Nothing else failed. Every suite of a0.8.3's cells passed in every cell, and so did words-cards. Each cell's device log has one `--- adb lost` line, at the same moment for both emulators (04:10:20 and 05:02:36–48 UTC). The suites went on after it and passed.

**Parseh's fault: the Words sheets end under the gesture bar.** The sheets of Your words, forgetting, a reset and Add to a set are drawn by Parseh's `lib/words.css` (`.wd-sheet`). They reach the foot of the screen without the app's bottom inset (`--app-inset-bottom`), so their last button lies partly under Android's gesture bar. On the phone the screenshot shows the gesture handle drawn across Cancel. The tablet's Add a word sheet does the same with Done. The device check measures it in CSS pixels:

| Form | Gesture bar from | Last buttons end at |
|---|---:|---|
| Phone upright | 891 | Cancel or Done 901 (forget, add to a set, filters, reset) |
| Phone sideways | 388 | 398, and the filters' "When it comes back" at 396 |
| Tablet upright | 1,248 | 1,266 |
| Tablet sideways | 768 | 786 |

The fault was reported to Parseh's coordinator, and nothing in the app works around it. Parseh mends it in its next candidate.

**More of Parseh's elements under the gesture bar.** In the app's WebView, `env(safe-area-inset-bottom)` resolves to 0, upright and sideways. The app gives the bar's height as `--app-inset-bottom` (24 px on the Pixel 7, 32 px on the Pixel Tablet). Every Parseh element on the coordinator's list that added only `env()` was measured on rc1's debug APK, on a Pixel 7. Each was opened by Parseh's own code in the app: the ⚙ sheet of a real reader, the Working pill (`ParsehActivity.local`), Review later with ten rows (`ParsehLater.add`) and its Undo line (`ParsehLater.remove`), a Devkit notice (`Devkit.notice`), and the studio's LaTeX dialog (`openLatexOverlay`). Distances past the bar's top (891 upright, 388 sideways), in CSS pixels:

| Element | Upright | Sideways |
|---|---:|---:|
| ⚙ sheet, index pane: "Explain the buttons" | clear | 8.3 under |
| Working pill in the add flow | clear | 10.2 under |
| Review later, last row | 12.3 under | 12.2 under |
| "removed · Undo": the line / its Undo | 8 / 2 under | 8.2 / 2.2 under |
| Devkit notice: the rail / its × | 16 / 7.3 under | 16.2 / 7.4 under |
| LaTeX dialog: Cancel and Insert | 4.9 under | clear |
| `.pf-bar` under its 12 px base rule (no phone reader) | 12 under | 12.2 under |

The phone reader's `.pf-bar` (84 px), `.am-walk` and `.am-editfloat` were clear. `.tb-takeall` is part of the take bar, above the list, and scrolls with the page. Parseh took all of these into rc2.

## The second candidate (a0.8.4-rc2)

Parseh built `parseh-a0.8.4-rc2.zip` at commit `ae4ff843`, which was not pushed: 1,400 files in 25,811,776 bytes, SHA-256 `d2de847c3a83ee93c31878a3a8d11f8a88d42c2e74be0f137789dfc6af38d913`. Since rc1 it brings:

- the Words sheets' bottom padding, `max(env(safe-area-inset-bottom), var(--app-inset-bottom))`;
- the same padding on the elements in the table above, `.pf-bar`, `.am-walk` and `.am-editfloat`;
- saving the word list without waiting on a whole-disk sync;
- Mizan: Persian–English sentences from OPUS, a seventh outside collection, ticked by default.

`tools/payload.py --variant debug --archive` accepted the zip and its checksum. `tools/release-check.sh --provisional` ran on 15 December 2026 from 12:11 UTC. It ran from a fresh disposable clone of Android `3d3c219a0bf35e787a848a02ab0d0ad853a22a70`, with the local tag `android-a0.8.4-8` as before and its emulators on ports 5564 and 5566 (`PARSEH_CHECK_PORTS`). The checkout of the fixtures was a detached Parseh worktree at `ae4ff843`.

**The first run** (12:11–14:02 UTC, Android `3d3c219`) failed three cells. Parseh's code was not at fault in any of them:
- **Phone sideways, words-list.** The check said the filters' "When it comes back" select ended at 396, under the bar from 388. The screenshot shows it hidden inside the sheet's scrolled body (85–262), not under the bar. The check measured controls without their clip, and was mended (below).
- **Tablet sideways, launch-device.** The Words list read from memory said "فارسی Persian no pack here or on bruno-kubuntu", and the live one only "فارسی Persian". The live drawing was read before Parseh adds that line, after its take bar's requests answer. The check now waits for the live drawing to hold still for a second.
- **Tablet upright, platform.** After Android back in the fullscreen player, `document.documentElement` was null. The app waits 400 ms for a page to answer back, and the host was heavily loaded then (load about 26, with this lane's own emulators and the Mizan build beside it). rc2 changed nothing near the player. It did not happen again.

A retry was stopped, because its checks were the unmended ones. The record was made by a second, full run from a fresh disposable clone of Android `5ced907a74188389e16fc89e9ca62c83f5fa2ef1`, which has the two mended checks. It ran from 14:14 to 15:58 UTC, and a retry of one cell ran from 15:58 to 16:47 UTC.

| Item | Result |
|---|---|
| Unsigned provisional APK | 261,179,125 bytes, SHA-256 `50f52324b130ae6b685e6781ce7a97bbd4108d904a0b1acd506ff8a4adb446d0` (218,276 bytes larger than rc1's). The first run's differed only in `META-INF/version-control-info.textproto`, the commit it was built from. |
| Debug APK | 262,272,744 bytes, SHA-256 `3539e0e369b11d88b0b1a6c8c2791f27714397c80359d9c2f13fcd2eae597c5b`, the same in both runs |
| Host checks | Unit tests, the translator against the reference, interrupted private-tree update, payload against the candidate's checksum, 16 KB zip alignment, 16 KB ELF alignment (230 libraries), provisional identity: pass |
| Pixel 7 upright | Pass, 94 checks |
| Pixel Tablet upright | Pass, 94 checks |
| Pixel 7 sideways | Pass, 96 checks, notifications denied, export recovery included |
| Pixel Tablet sideways | Pass on `--retry`, 94 checks (see below) |

**The tablet held sideways, first attempt.** Every suite before it had passed, and every step of launch-device up to the cold launches. After the door to the books had been timed, the check returned to the hub and waited until the app had saved "/" as the page to open. The next cold launch then opened `/m/books/`, and the check stopped: `('/youtube/', '/m/books/')`. The step passed in the other three cells, on the retry, and in every cell of rc1. The cause was the check's own wait, found afterwards (below). Its one `--- adb lost` line was half an hour earlier (15:28:56 UTC), after which the suites had gone on and passed.

**Why the cold launch reopened the books.** The app saves the page it is on with `SharedPreferences.apply()`, which writes in the background. Android renames the old `MainActivity.xml` to `MainActivity.xml.bak`, writes and syncs the new file, and only then deletes the backup. If the process dies before that, Android restores the backup on the next start. The check waited only until the file said "/", which it does before the sync ends, and then force-stopped the app. Killed in that window, the app reopened the page from before, `/m/books/`.

This was found by repeating the step alone on rc2's debug APK, rebuilt from the same sources (SHA-256 `3539e0e3…`, the same as the run's), on the check's own emulators:

| Conditions | Wait | Tries | Reopened elsewhere | Backup still there at the wait |
|---|---|---:|---:|---:|
| Tablet held sideways, quiet host | the check's | 30 | 0 | 0 |
| Phone upright, quiet host | the check's | 30 | 0 | 0 |
| Tablet held sideways, disk pressure in the emulator | the check's | 30 | 1 | 1 |
| Phone upright, disk pressure, beside the tablet | the check's | 30 | 8 | 9 |
| Tablet held sideways, disk pressure | the mended one | 60 | 0 | 0 |
| Phone upright, disk pressure, beside the tablet | the mended one | 60 | 0 | 0 |
| Tablet held sideways, disk pressure, beside the phone | the mended one | 60 | 0 | 0 |

The disk pressure is a loop of `dd … conv=fsync` inside the emulator, which slows each sync as a loaded host does. Each try that reopened the books had the backup, holding `/m/books/`, when the wait passed (13 ms to 1.9 s after the hub arrived), and still after the force-stop. In one try the backup held "/" already, and it reopened "/".

The app needs no mend. Android finishes the writes of `apply()` when an activity stops, so leaving Parseh, or sweeping it out of the recent apps, keeps the page. Only a process killed while Parseh is in front and within the sync loses it, and it then opens the page from a moment before. `am force-stop` is such a kill. The check now waits until the file says "/" and the backup is gone (`tests/android/launch_device.py`). The full launch-device check passed with it on the tablet held sideways : its eight steps, the four cold doors painting 378 to 400 ms after the tap.

Each cell's device log has one `--- adb lost` line, at the same moment for both emulators (14:37:53 and 15:28:55 UTC; on the retry, 16:19:22 UTC). The suites went on after it and passed. words-list and words-cards passed in every cell.

**The gesture bar on rc2.** words-list measures every sheet's buttons in every cell (forget, add to a set, filters, reset):

| Form | Gesture bar from | Last buttons end at |
|---|---:|---|
| Phone upright | 891 | Cancel or Done 877 (14 above) |
| Phone sideways | 388 | Cancel or Done 374, the filters' last select 254 inside its scrolled body |
| Tablet upright | 1,248 | 1,234 |
| Tablet sideways | 768 | 754 |

The other elements were measured again, by the same means, on rc2's debug APK. On the Pixel 7, bottoms in CSS pixels, with the bar from 891 upright and 388 sideways:

| Element | Upright | Sideways |
|---|---:|---:|
| ⚙ sheet, index pane: "Explain the buttons" | 848.5 | 372.3 |
| ⚙ sheet, theme pane: its last button | 858.7 | 356.2 |
| Working pill in the add flow | 774 | 374.2 |
| Working pill on the reader and the hub | 877 | 374.2 |
| The add flow's Next (Back, sideways) | 883 | 372.2 |
| Review later, last row | 879.3 | 376.2 |
| "removed · Undo": the line / its Undo | 875 / 869 | 372.2 / 366.2 |
| Devkit notice: the rail / its × | 891 / 882.3 | 388.2 / 379.4 |
| LaTeX dialog: Cancel and Insert | 871.9 | 374.7 |
| `.pf-bar`, the phone reader's | 807 | 304.2 |
| `.pf-bar` under its 12 px base rule | 879 | 376.2 |
| `.am-walk` / `.am-editfloat` | 795 / 803 | 292.2 / 300.2 |

Each ends above the bar. A notice's rail ends exactly at the bar's top; sideways the 0.2 is the viewport's fraction (412.2 px). The LaTeX dialog's own strip still reaches 907 upright, but only as the background behind its padding. On the Pixel Tablet (bar from 1,248 upright and 768 sideways), Add a word's Done ends at 1,234 and 754. The reader's `.pf-bar` ends at 1,164 and 684.

**Mizan on the device.** A computer was unpacked from rc2's debug APK. It got the fa-en sentences with every collection ticked (Mizan as given, 266,221 pairs, in 160 s) and built the fa-en pack in 40 minutes. The pack has 9,525 words, and its line says "sentences from other collections: Mizan 50043 (6504 words reached three because of it), …". On the busy host, about 30 of those 40 minutes went on "the transliteration line's unread words, 57286 sentences". The Pixel 7 got the pack by the real pairing, sync and Get (66,723,840 bytes).
- **The pair's collections.** A device has no sentences of its own, so it does not show the get-the-sentences sheet. The pair's page names the collections only in the pack's own line, the same "sentences from other collections: Mizan 50043 …".
- **An exercise from Mizan.** بابا is drawn from Mizan alone. Made a word to learn (`/words/api/study-it`), it was the first exercise: «بابا سوار می‌شود و ماشین را روشن می‌کند.», to choose its meaning. Its note said "Added by you on 2026-12-15. A sentence and its translation, both by people, from Mizan. Mizan; CC BY 4.0."
- **The ⓘ sheet,** opened by a touch, said "Mizan (Kashefi 2018), CC BY 4.0, from OPUS." It gave a link, "Where it comes from" (github.com/omidkashefi/Mizan), and then "Kashefi, O. (2018). MIZAN: a large persian-english parallel corpus. Computing Research Repository, arXiv:1801.02107. Thanks to OPUS for providing this service." Its last button ended at 877, above the bar.

## What a0.8.4 asks of the app

Parseh's own suites drove these in its harness only. The two new checks drive them on the device, with real touches, Android's back and the device's keyboard. Both run in every cell (`tools/acceptance/run-cell.sh`) and need no network. Their data are Parseh's own fixtures, made by Parseh's test scripts in the checkout the cell checks against.

- **[words-list](../tests/android/words_list_device.py)** (new):
  - **Your words.** "Your words (70)" opened the list at a touch. Scrolled by a finger, the search bar stuck under the app's bar (← Back to the pair). On a short screen held sideways the app's bar scrolls away, and the search bar takes the top; it is never behind the bar.
  - **The keyboard.** A touch on the search brought up the soft keyboard. Upright, the first two rows stayed above it (phone: rows end at 444 and 514 px of 578 left). Text typed with the keyboard found the word (`banc` → banca).
  - **Arabic letters.** «ديروز», typed with Arabic letters (ي for ی), found دیروز. adb types only ASCII, so this text went in as a keyboard's commit does (`Input.insertText`).
  - **A row** opened the word's page at a touch.
  - **Android's back** closed the forget, add to a set, filters and reset sheets, with the page staying.
  - **On this device only.** With the computer silent (SIGSTOP) and an answer made here that it had not had, the forget sheet appeared after the device's sync attempt (55.4–55.6 s). It greyed the button: "Not possible now: a change made here has not reached bruno-kubuntu yet: sync first."
  - **Reset and bring back.** Reset on every device took a second press, then showed "Reset on 15 Dec: Bring back 57 words until 14 Jan 2027". Bring back took 1.5 s at a touch, and all 62 schedules came back.
  - **Sets of your own.** A set, Colours, was named with the keyboard. A word was put in from its page, and arancione from Add a word ("It comes when you study Colours."). The card said "2 words · 2 not studied yet", and Topics listed "Colours (your set)". Study opened "Studying: your set Colours." on the first word put in.
  - **Choosing the set.** On a phone the chooser is Android's own list dialog, touched for real. On a tablet the WebView draws a dropdown that uiautomator does not see and that opens in a different place each time. There the choice is made on the select element, so a tablet's dropdown is not driven.
  - **A fill-in.** "Tap a blank to choose its word." sat under the bank. The blank was filled by touches. Once answered, the cue's translation was shown once, not a second time.
  - **The gesture bar.** Every sheet's buttons must end above the gesture bar. This part is red on rc1 (above) and green on rc2. Since rc2 the check scrolls a sheet's body to its end and measures each control where it is drawn, cut to the sheet's boxes that clip it. Held sideways, the filters' Topic and Order selects lie past the body's foot, hidden by its clip and reached by scrolling. Measured without that clip, they ended at 396, and the check called them under the bar (rc1's "396" above is that miscount). With the sheets' inset taken away, Done is still caught.
- **[words-cards](../tests/android/words_cards_device.py)** (new) passed in every cell:
  - **A picture card** (Parseh's `words_picture_harness.py` pack, with pictograms). Before the answer, a touch on the asked word said "This is the word the exercise asks: it opens after the answer." After a wrong answer by touch, داخل opened its entry (inside), with the dictionary's entry and a translated sentence under it. Android's back closed each cloud.
  - **The Persian line** (`words_ezafe_device.py`, a pack by the real builder). Before the answer the line read `ketāb man bā ___ bozorg šoru' mi-šavad.`. The blank was filled by touches. After the answer it read `ketāb man bā harf-e bozorg šoru' mi-šavad.`: the written ezafe, not the parse's.
  - **A compound verb** (`words_bridge_harness.py`). Both pieces, سفارش and دادم, were marked. A touch said «سفارش دادم — to order». After the answer, دادم opened سفارش دادن with both pieces marked.
  - **The app's own translator, failing.** Given a model it cannot use, the app's translator refused with its own reason ("… a model's spec lacks layers."). Parseh's seam (`ParsehMT.failure`, `failNode`) gave the same words with no memory rule (`kind: ''`), and its link "Settings → Reading help" went to `/m/settings/reading/#translators-it-en`.

Before the rehearsal, the two checks ran on the rc1 debug APK on a Pixel 7 and a Pixel Tablet, upright and sideways. Everything passed but the gesture bar, as in the cells.

**What the cells do not cover:**
- **The machine card's new paragraph.** "A practice pack’s machine readings are made when the pack is assembled …" is drawn only where the device has a translator of its own, which needs a model download. words-readings still checks the card's first paragraph and the ⓘ sheet's "when the pack was assembled, and kept in the pack". `tests/android/translator_device.py` gets a model, but it is run by hand.
- **The Persian help on the real fa-it pack** («سفارش دادم — ordinare»). The cells use Parseh's fa-en fixture of the same sentence, «سفارش دادم — to order».
- **Packs for a pair without English** come by sync and need nothing new in the app. Their card was not driven on the device.
- **Mizan** is not in the cells: it needs a 59 MB download and a 40-minute pack build on the computer. It was driven once by hand on rc2 (above).
- **On a phone held sideways**, the keyboard leaves about 150 of 412 px. The search field stays in view, and the first rows are reached by scrolling. Recorded, not asked.

## Limits

- No release key was used. Signing, GitHub's build and a signed in-place upgrade from build 8 are still to come.
- Only a real phone can show the gesture bar's real height, the soft keyboard of the owner's phone, an Arabic or Persian keyboard typing (not a commit through DevTools), and a tablet's dropdown touched.
