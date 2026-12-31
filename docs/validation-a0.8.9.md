# Android validation for a0.8.9

Build 14 brings the app up to Parseh a0.8.9 and ends a reader's build with the engine that asked for it. The build before it, 13, was checked on a phone held upright ([validation for a0.8.8](validation-a0.8.8.md)). The app's own code has changed since, so this build was checked on every cell.

## The pin (build 14)

Build 14 pins Parseh a0.8.9:
- release commit `5b217d377fe450caa0327112895b1581de313f82`;
- zip SHA-256 `a883f9d3bc63d579740bdd0114dd682659ad08575eb20c44ee24155d5f109c9b`.

The zip was built at that commit with Parseh's `lib/release.py`. It is byte for byte the zip GitHub built from the tag for its draft, and the check ran on those bytes before the draft was published.

## What changed in the app

Between `android-a0.8.8-13` and `android-a0.8.9-14`:
- **No build outlives its engine** (`BuildProcess`, `BuildService`, `IBuild.aidl`). When Android killed the engine while a book's reader was being made, the build went on by itself, beside the one the next start began. Now it ends at once, and the next start does the work again ([responsive.md](responsive.md)).
- **The checks**: the suite kills the engine during a build and sees the build end with it (`tests/android/build_end.py`, 3 more PASS lines). reading-device touches an empty place clear of every button, told below.
- **The check names no computer.** `tools/opusmt_models.py` gets the translator's models from where they are published. `tools/android-env.sh` looks in the usual places, and in `tools/android-env.local.sh` for a computer's own.
- `app/build.gradle.kts`: the build number, 13 to 14; `parseh.lock`. The pin's lines in `README.md` and `docs/releasing.md` came with this page, after the tag.

The wheelhouse: unchanged at wheels-cp312-1.

## The release check (build 14)

`tools/release-check.sh android-a0.8.9-14` ran in full on 31 December 2026, from 20:18 to 23:28 UTC (3 h 10 min 6 s), on the tagged commit `d16074fa93c783f126d19b4c96ca6c2b70d24dfc`. All 47 device units passed on their first run, with no retry.

```
2026-12-31T20:18:35Z Release check of android-a0.8.9-14 at d16074fa93c783f126d19b4c96ca6c2b70d24dfc
2026-12-31T23:28:41Z PASS: release check of android-a0.8.9-14 (all-cells). Unsigned SHA-256 04786fb0480f6b37c2e0e5aa5b2c445c1f2aca66f0da201401a4722c4269c03d
```

`record.json`: result `pass`, set `all-cells`, nothing unchecked, payload `a883f9d3…9c9b`, unsigned SHA-256 `04786fb0480f6b37c2e0e5aa5b2c445c1f2aca66f0da201401a4722c4269c03d`, debug SHA-256 `aae051f4bb0ef414396b741f41571a1de36674d7ca93db08fff130bd456e60a8`.

**Host checks**, all PASS:
- the unit tests;
- the translator against the reference;
- the interrupted private-tree update;
- the payload against the release checksum;
- 16 KB zip and ELF alignment;
- no site stand-in in the release APK, and the check that finds the debug APK's;
- the release identity.

**On the emulators**, a Pixel 7 and a Pixel Tablet. The release smoke (1 PASS line, 19 s) and the upgrade from build 13 (28 PASS lines, 162 s) ran once. The others ran in each cell:

| Unit | PASS lines | Phone upright | Phone sideways | Tablet upright | Tablet sideways |
|---|---|---|---|---|---|
| locked-sync | 6 | 531 s | 544 s | 545 s | 546 s |
| locked-sync, a restart of the device | 1 | 104 s | 106 s | 105 s | 104 s |
| the suite | 32 (phone sideways 31) | 179 s | 174 s | 180 s | 185 s |
| answers | 7 | 17 s | 18 s | 19 s | 18 s |
| sync-device | 6 | 17 s | 18 s | 16 s | 16 s |
| site-view | 13 | 140 s | 141 s | 143 s | 142 s |
| reading-device | 16 | 82 s | 81 s | 79 s | 79 s |
| locked-sync, the hourly worker | 1 | 713 s | 707 s | 709 s | 708 s |
| stays-alive | 1 | 635 s | 643 s | 634 s | 634 s |
| responsive | 1 | 143 s | 143 s | 143 s | 144 s |
| work-cards | 3 | 186 s | 185 s | 186 s | 186 s |
| export-recovery | 3 | | 21 s | | |

The phone held sideways refuses notifications, so its suite has one line less.

**The upgrade cell**, build 13 updated in place: the device's name, a document and its unsaved line, a book, a Review later item, and a word with its answers and its next review were all there after the update. While it wrote in build 13, the document's title was typed three times before the field held it exactly. Android's accessibility tree left out the unsaved line and the book for 10 s each, while the page showed them.

Each cell's device log has one `--- adb lost` line, at the restart of the device that locked-sync's second unit makes on purpose.

## The check before it, and its red

**The first whole check**, on 31 December from 17:01 to 20:12 UTC, on the same zip, tag then at `c34d0ea`: the host checks and 46 of 47 units passed. **phone sideways, reading-device** was red (15 of 16 PASS lines). It was the suite's first run on a phone held sideways: it came with build 13, which was checked upright only.
- **The cause: the check's own touch.** To close a word's cloud the suite touches an empty place of the page. On the sideways screen that place was 5 px below the ← button, and Android gives a touch so near to the button. The book closed and the shelf came back, 4 times of 4. The PASS line before it ("the cloud closed") was false, because leaving the book closes the cloud too.
- **The mend** (`d16074f`): the suite touches a place at least 24 px from anything that can be pressed, and holds the book to staying open. The app and Parseh did not change. The suite then passed on a phone sideways, 16 of 16, and the whole check ran anew.

## The owner's phone check

Nothing was said about a phone for this build. It holds nothing back: the owner publishes, then updates their own phone ([why](releasing.md#the-owners-phone-check)).

## Not run

- **Parseh's own pages inside the app** (a085-pages, launch-device and the Words suites). No page file is among the 16 files of the payload that changed since build 13. They last passed for build 13, on a phone upright.
- **What no check on this computer covers** ([the list](phone-check.md#what-nothing-covers)):
  - the update through a phone's own installer, with the owner's signing key, on an ARM phone; a practice pack kept over an update; a phone's own speed;
  - on a device: a look-up in a dictionary of its real size, a text glossed on the device, a translation asked for in a book's reader, a film's sound as heard;
  - the emulator's keyboard typing into the build under check: reading-device opens and closes it, but its letters go straight into the page; only the upgrade cell types through it, in the previous build;
  - a phone's own keyboard and gesture bar, a share from the owner's own apps, a real microphone and camera and a recording played back, a phone's battery rules, a real Wi-Fi and a computer leaving it;
  - a word asked of the real Dehkhoda site: the site view was checked on a stand-in only.
