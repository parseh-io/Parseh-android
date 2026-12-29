# Android validation for a0.8.7

Build 12 brings the app up to Parseh a0.8.7. The last build checked on devices was build 10 ([validation for a0.8.5](validation-a0.8.5.md)); build 11 had the host checks alone ([validation for a0.8.6](validation-a0.8.6.md)).

## The pin (build 12)

Build 12 pins Parseh a0.8.7:
- release commit `1a088dac286ab7fefeb8141e11fbd6927574ba57`;
- zip SHA-256 `11aa2ad891f21c820125362646085fd17d6f0d0b0b43e071abaea3519adc24d7`.

The zip was built at that commit with Parseh's `lib/release.py`, and the check started on those bytes just before publication. After publication, on 27 December 2026, the published `.sha256` was fetched and was identical.

An earlier build of a0.8.7 (`ec6dbcfa`, zip `dcc23dfb…fe0a`) was checked in full the same day and never published: 62 device units passed and 9 were red. Six reds were proven faults of the checks, and the words-list red was the check comparing the device's clock with the computer's (shown with the clock set behind). The scanner step and the upgrade came and went; their cause is likely the checks' timing. The checks were mended (`8f61e2d`), and the pin moved to the zip above (`bf9c39b`).

## What changed in the app

Between `android-a0.8.6-11` and `android-a0.8.7-12`:
- **The Dehkhoda view** (`SiteActivity`, `SitePolicy`, `site_capture.js`): an online dictionary's own page of one word, in a process of its own; [webview.md](webview.md).
- **Back** (`Navigation.java`): the Dictionary door and the Texts shelf are shelves of the hub's.
- **The page fills the window after the display size changes** (`MainActivity`).
- **The release check**: one command and one emulator at a time, the upgrade cell, the site-view suite, the busy-computer rule, a record that says what ran.
- `app/build.gradle.kts`: the build number, 11 to 12; `parseh.lock`, and the pin's lines in `README.md` and `docs/releasing.md`.

The wheelhouse: unchanged at wheels-cp312-1.

In the payload, for devices: the books an older version built are built again after an update (`lib/readerpass.py`).

## The release check (build 12)

`tools/release-check.sh android-a0.8.7-12` ran in full on 28 December 2026, from 01:24 to 04:58 UTC, on the tagged commit `aa6ba5a24907bab08e019989c635765b0ca2197f`. All 71 device units passed on their first run, with no retry.

```
2026-12-28T01:24:02Z Release check of android-a0.8.7-12 at aa6ba5a24907bab08e019989c635765b0ca2197f
2026-12-28T04:58:36Z PASS: release check of android-a0.8.7-12 (all-cells). Unsigned SHA-256 fbbfa8339fe334bb46fe0c217ece7160f1283ec2de4b877895f7596cd82768a4
```

`record.json`: result `pass`, set `all-cells`, payload `11aa2ad8…24d7`, unsigned SHA-256 `fbbfa8339fe334bb46fe0c217ece7160f1283ec2de4b877895f7596cd82768a4`, debug SHA-256 `93d3cde604055dba3060cdad54d144acf35df37ce994d90a1c563faaaaf73da9`.

**Host checks**, all PASS:
- the unit tests;
- the translator against the reference;
- the interrupted private-tree update;
- the payload against the release checksum;
- 16 KB zip and ELF alignment;
- no site stand-in in the release APK, and the check that finds the debug APK's;
- the release identity.

| Cell | Units | PASS lines |
|---|---|---|
| phone upright | 17 of 17 | 143 |
| phone sideways | 18 of 18 | 145 |
| tablet upright | 17 of 17 | 143 |
| tablet sideways | 17 of 17 | 143 |

The release smoke passed as well.

**The upgrade cell**, build 11 updated in place: 24 PASS lines. The device's name, a document, its unsaved line, a book and a shared Review later item were each in the app's own files after the update, and on Parseh's page. Android's accessibility tree left out two of the five for 10 s (the unsaved line and the shared item) while the page showed them.

## The check before it, and its reds

The same zip was first checked in full at `bf9c39b`, on 27 December from 19:58 UTC: 69 of 71 units passed. The one retry passed the tablet's suite, and the upgrade was red again, so that check gave no passing record.
- **The upgrade cell, twice: the test's reading of the page.** It read Parseh's pages through Android's accessibility tree, which sometimes gives only part of a drawn page. Outside the record the shared item was on the screen and in the app's files in all four runs that reached it. In one more run the shelf showed no book; that run kept no picture and no log, so the same cause is likely, not proven. The cell now reads the files and asks the page itself (`tests/android/webpage.py`). It then passed five times in a row before this check.
- **tablet sideways, the suite: a Back pressed too early.** The press came at 00:57:25.865, 1 ms before the other app's window had registered for it (.866), and was lost. The test now waits until that window has the keys.

`aa6ba5a` differs from `bf9c39b` in the tests alone.

## Looked at by hand before the pin

On an emulator, 27 December 2026, on Parseh commits before the release (`3feabe15`, `d7c4e11f`), not on the published zip:
- An update over 11 books whose readers a0.8.6 had built. The pass began after the first page and the launch's sync. Short books took under 1 s, 50 to 70 chapters 1.4 to 2.3 s, 300 chapters 8.6 to 11.6 s. A book broken on purpose kept its reader and was named.
- A book held without its recording kept its play controls, and played after the recording was fetched.
- The app stopped in mid-pass: every reader whole, the next start built the rest.
- A sync held open: the pass waited, at launch and in mid-pass.
- Back closed an open gloss cloud first, in the player and in the reader.

## The owner's phone check

The fifteen steps of the [phone check](phone-check.md) were not answered one by one, so this page gives no answer for any of them. The owner published build 12, then updated their own phone and found everything fine. Their words, on 29 December 2026:

> I update always after publishing, let's do it this way, I trust your internal checks, in my phone I did the update and everything was fine

The phone's model, its Android and WebView versions and the build it was updated from were not noted. "Everything was fine" is a report on the whole app, not a result for a step: the parts below stay listed as not run.

## Not run

- **Of the phone check's steps, what no check covered** (the [table](phone-check.md#what-the-release-check-covers) says what was covered):
  - the update through a phone's own installer, with the owner's signing key, on an ARM phone; the Words progress over an update; a phone's own speed (steps 1 to 3);
  - on a device: a word's cloud in a book's reader (4; opened by hand on an emulator before the pin, as said above), a look-up in the Dictionary door (5), the Texts shelf (6), a translation made by the app's own translator (8), a video playing after a touch and from a touched line (9);
  - a phone's own keyboard and gesture bar (7), a share from the owner's own apps (10), a real microphone and camera, and a recording played back (11), a real phone's battery rules (12), Wi-Fi turned off and on (13);
  - a word asked of the real Dehkhoda site (15): the site view was checked on a stand-in only.
- An import running during the readers' pass; a slow device; a book too big for a device to build; a cloud over the full-screen video.
- What the record lists as unchecked: the player look-up's "sound from KaamelDict" mark, in all four cells (not reached by touches on the device).
- The shelf in the first seconds after an update, while the books' readers are being built again.
