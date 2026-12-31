# Android validation for a0.8.8

Build 13 brings the app up to Parseh a0.8.8. The build before it, 12, was checked on every cell ([validation for a0.8.7](validation-a0.8.7.md)). The app's own code has not changed since.

## The pin (build 13)

Build 13 pins Parseh a0.8.8:
- release commit `dabe6164ff3295c3202ff43587c83ce500787710`;
- zip SHA-256 `070eb7920e275c44530573318acc95a59f86138dbc909bdf46251b1826f8cc98`.

The zip is the published one, fetched on 31 December 2026. It agrees with its published `.sha256`, and it is byte for byte a zip built on this computer from the tag with Parseh's `lib/release.py`.

Parseh's tag moved once. It stood at `3afc17b5` (zip `fb06409f…48e9`) while the release was a draft, and build 13 was first pinned there. It moved to `dabe6164` for the lost press told below, and the pin followed (`b456f7b`).

## What changed in the app

Between `android-a0.8.7-12` and `android-a0.8.8-13`:
- **The app's own code** (`app/src`): nothing. What is new comes with Parseh's payload.
- **The checks**: a new suite, reading-device (a word's cloud in a book, a video, the Dictionary door, the Texts shelf, the app's own translator, the network off and on). The upgrade cell now carries a word with its answers over the update, and reads back what it typed. Parseh's pages suites are held to build 12's own PASS counts.
- **The check's emulator**: adb reaches it through a relay (`tools/adb_relay.py`), which ends the runs lost to "adb lost the emulator" ([why](releasing.md#build-and-test-on-your-machine)).
- `app/build.gradle.kts`: the build number, 12 to 13; `parseh.lock`, and the pin's lines in `README.md` and `docs/releasing.md`.

The wheelhouse: unchanged at wheels-cp312-1.

## The release check (build 13)

`tools/release-check.sh android-a0.8.8-13` ran in full on 31 December 2026, from 06:04 to 06:39 UTC (35 min 4 s), on the tagged commit `b456f7b80d01b9fc803664e07d7011f3240a64e8`. All 17 device units passed on their first run, with no retry.

```
2026-12-31T06:04:36Z Release check of android-a0.8.8-13 at b456f7b80d01b9fc803664e07d7011f3240a64e8
2026-12-31T06:39:40Z PASS: release check of android-a0.8.8-13 (default). Unsigned SHA-256 32fcf1cba0913eadb48fe5dd1b5f90144a77befc13de1167b42071497878ee9b
```

`record.json`: result `pass`, set `default` (the app's own code is build 12's), nothing unchecked, payload `070eb792…cc98`, unsigned SHA-256 `32fcf1cba0913eadb48fe5dd1b5f90144a77befc13de1167b42071497878ee9b`, debug SHA-256 `6175a1dcec26deae3379a516415131b33a2ade0ac289ff4050fbf83f3720810f`.

**Host checks**, all PASS:
- the unit tests;
- the translator against the reference;
- the interrupted private-tree update;
- the payload against the release checksum;
- 16 KB zip and ELF alignment;
- no site stand-in in the release APK, and the check that finds the debug APK's;
- the release identity.

**On the emulator**, a Pixel 7 held upright:

| Unit | PASS lines | Time |
|---|---|---|
| release smoke | 1 | 19 s |
| upgrade from build 12 | 28 | 160 s |
| locked-sync | 6 | 530 s |
| locked-sync, a restart of the device | 1 | 104 s |
| the suite | 29 | 151 s |
| answers | 7 | 17 s |
| sync-device | 6 | 18 s |
| site-view | 13 | 140 s |
| reading-device | 16 | 82 s |
| a085-pages | 37 | 129 s |
| launch-device | 8 | 63 s |
| words-after | 5 | 88 s |
| words-cards | 6 | 40 s |
| words-device | 5 | 56 s |
| words-list | 16 | 150 s |
| words-readings | 1 | 13 s |
| work-cards | 3 | 186 s |

**The upgrade cell**, build 12 updated in place: the device's name, a document and its unsaved line, a book, a Review later item, and a word with its answers and its next review were all there after the update. While it wrote in build 12, the emulator's keyboard added one stray letter to the document's title. The cell reads back what it types, took the text out and typed it again.

The device log has one `--- adb lost` line, at the restart of the device that locked-sync's second unit makes on purpose.

## The checks before it, and their reds

No red was run again until green: each cause was found first, then mended, and the whole check ran anew.

**The first whole check**, on 31 December from 03:30 to 04:04 UTC, on Parseh `3afc17b5`, tag then at `bbdf0a8`: the host checks and 16 of 17 units passed. **phone upright, locked-sync** was red ("Timed out waiting for /m/books/", 3 of 5 PASS lines).
- **The cause: a fault of Parseh's pages, there since a0.8.5.** The test woke the screen and at once sent the open page, the Videos shelf, to Books. A shelf shown again after a sync loads itself anew, and that load took the place of the page just asked for. A person's press in that moment could be lost the same way.
- **Seen again on an emulator**, with a film added while the screen was off: on `3afc17b5`, 28 of 40 presses at the moment of waking arrived. On Parseh's mend, `dabe6164`, 40 of 40 did. The shelf still redrew when nobody pressed (5 of 5), and pages still loaded themselves anew after a deleted video and after Take all (once each).
- **What the check has now.** locked-sync presses 20 times at the very moment of waking and is red if one is lost; on `3afc17b5` it was red, 7 of 20 lost (`08178fc`). Its other steps leave the shelf once it shows the film that moved (`b4a6a91`).

**The second whole check**, on 31 December from 04:22 to 04:29 UTC, on the same zip, tag then at `b4a6a91`: the host checks, the release smoke and the upgrade passed. Then adb lost the emulator at locked-sync's first lock. The app stayed installed, so the 14 units after it refused to start: 15 reds from one loss.
- **The cause: the emulator.** Traced with `strace`, emulator 37.3.10 closes the adb connection itself, now and then, after the device sends one message longer than 64 KB (2 of 364 such messages; none of 23 058 shorter ones). On one boot, 7 of 360 outputs of 600 KB were cut off, and none of 180 when sent in messages of 32 KB.
- **The mend** (`aa0ec59`): a relay that makes adb ask for messages of 32 KB at most. Without it, 21 of 59 short runs of screen locks lost adb; with it, none of 27. No test, limit or retry changed.
- The records of builds 4, 8 and 10 tell of losses with the same signs, which were run again then without a known cause.

**The rehearsal**, on 29 December, on Parseh `c74735e8` before the release: 34 min 42 s, 13 of 17 units passed. Four were red, each by the check's own fault, mended in `fab1780` and then green whole:
- **the upgrade cell** waited for Review later's heading in capitals, which the page does not hold;
- **reading-device** expected Back from an entry to go to the door at once (it goes to the language's search first), and asked the Italian translator, which needs 641 MB of free memory that the emulator had not; it now uses the smallest model;
- **a085-pages** drew a different exercise on that day, and looked for the mark "sound from KaamelDict" in the wrong place;
- **words-list** typed with adb's keys, which could give the first letter twice, with a0.8.7 too.

**Host checks alone** passed on `b9f600a8`, `46e44dad`, `30b6cfad` and `dabe6164`, before the tag stood there. No device unit ran in them.

## Looked at by hand before the pin

On an emulator, 30 and 31 December 2026, on Parseh `b9f600a8`, `46e44dad` and `30b6cfad`, not on the published zip. The published zip differs from `30b6cfad` in the changelog, What's new, pages of the guide and the mend of the lost press (`lib/pagezoom.js`, `lib/parseh.js`, `lib/make_index.py`). What was found wrong in the first two looks was mended in Parseh and seen mended in the next:
- **Words, held sideways.** What an answer says stands under the exercise, not over the buttons (16 of 16). The first touch on "Check" was answered: 18 of 18 at letter sizes 1.0 to 2.0, and 40 of 40 card after card. The ratings' words stay inside their buttons.
- **An add or a replace cut by a kill.** A book killed at "Making the reader" was ready 11 to 12 s after the next start. A cut replace ended whole, or gave the old copy back. The hidden folders left behind were gone.
- **A held finger** on a word opened its menu in two books and a video. A tap on a phrase without a gloss answered.
- **The settings sheet** left the page where it was read.
- **"Open in the Dictionary"** is 48 px high, and it answered.

Small things seen and left for a later Parseh:
- the top 3 to 10 px of the answer's field went under the clock in 4 of 40 typed cards held sideways;
- a study page opened while the keyboard is already up hides "Check" until the keyboard goes;
- a book's own address, opened while its reader is still being made, says "Nothing here".

## The owner's phone check

Nothing was said about a phone for this build. It holds nothing back: the owner publishes, then updates their own phone ([why](releasing.md#the-owners-phone-check)).

## Not run

- **What no check on this computer covers** ([the list](phone-check.md#what-nothing-covers)):
  - the update through a phone's own installer, with the owner's signing key, on an ARM phone; a practice pack kept over an update; a phone's own speed;
  - on a device: a look-up in a dictionary of its real size, a text glossed on the device, a translation asked for in a book's reader, a film's sound as heard;
  - the emulator's keyboard typing into the build under check: words-list and reading-device open and close it, but their letters go straight into the page; only the upgrade cell types through it, in the previous build;
  - a phone's own keyboard and gesture bar, a share from the owner's own apps, a real microphone and camera and a recording played back, a phone's battery rules, a real Wi-Fi and a computer leaving it;
  - a word asked of the real Dehkhoda site: the site view was checked on a stand-in only.
- **The other cells** (phone sideways, tablet upright and sideways) and the long suites (the hourly worker, stays-alive, responsive, refused notifications). They run when the app's own code changes; they last passed for build 12, on the same code.
- **By hand**: "Copy the sentence" and "Copy the caption" in the held finger's menu; the ratings Again, Hard and Easy; closing the settings sheet by its × on a long video.
