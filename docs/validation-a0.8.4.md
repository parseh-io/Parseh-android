# Android validation for a0.8.4

This round rehearses the app on Parseh's unpublished a0.8.4 before Parseh is published. It also adds two device checks for what a0.8.4 asks of the app. Nothing is pinned yet: the pin waits for the published Parseh a0.8.4. Every result below is from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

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
  - **The gesture bar.** Every sheet's buttons must end above the gesture bar. This part is red on rc1 (above).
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
- **On a phone held sideways**, the keyboard leaves about 150 of 412 px. The search field stays in view, and the first rows are reached by scrolling. Recorded, not asked.

## Limits

- No release key was used. Signing, GitHub's build and a signed in-place upgrade from build 8 are still to come.
- Only a real phone can show the gesture bar's real height, the soft keyboard of the owner's phone, an Arabic or Persian keyboard typing (not a commit through DevTools), and a tablet's dropdown touched.
