# Android validation for a0.8.10

Build 15 brings the app up to Parseh a0.8.10, which mends how Parseh writes its glosses. The app's own code is build 14's, which was checked on every cell ([validation for a0.8.9](validation-a0.8.9.md)). This build was therefore checked on a phone held upright, with Parseh's own pages.

## The pin (build 15)

Build 15 pins Parseh a0.8.10:
- release commit `28ed050bd7406099deb4d9c7aa9ca3ccfa6a6cbf`;
- zip SHA-256 `8ab4fb6a65037652de888d80343970674ddb0c558207558f09d97e114155c20d`.

The zip was built at that commit with Parseh's `lib/release.py`. It is byte for byte the zip GitHub built from the tag for its draft, and the one Parseh then published.

## What changed in the app

Between `android-a0.8.9-14` and `android-a0.8.10-15`, only `app/build.gradle.kts` (the build number, 14 to 15) and `parseh.lock`. The pin's lines in `README.md` and `docs/releasing.md` came with this page, after the tag.

Of the payload, 41 files changed. Those of the program are the glossing's, the Dictionary door's, the translators' page in Settings and `serve.py`; the others are the guide and the documents.

The wheelhouse: unchanged at wheels-cp312-1.

## The release check (build 15)

`tools/release-check.sh android-a0.8.10-15` ran on 1 January 2027, from 06:58 to 07:34 UTC (36 min 41 s), on the tagged commit `4284f82d9a20ea4520b836be9dcbe399c67feb70`. All 17 device units passed on their first run, with no retry.

```
2027-01-01T06:58:15Z Release check of android-a0.8.10-15 at 4284f82d9a20ea4520b836be9dcbe399c67feb70
2027-01-01T07:34:56Z PASS: release check of android-a0.8.10-15 (default). Unsigned SHA-256 45db57b5abccf204792e41015c8a739518f242012cc4e25173917b4f3932bc2d
```

`record.json`: result `pass`, set `default`, nothing unchecked, payload `8ab4fb6a…c20d`, unsigned SHA-256 `45db57b5abccf204792e41015c8a739518f242012cc4e25173917b4f3932bc2d`, debug SHA-256 `f4a81f273e75179fdd19876fe06f7f4d67555c1b3032f7c745727f152348cb2c`.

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
| release smoke | 1 | 18 s |
| upgrade from build 14 | 28 | 166 s |
| locked-sync | 6 | 537 s |
| locked-sync, a restart of the device | 1 | 108 s |
| the suite | 32 | 182 s |
| answers | 7 | 17 s |
| sync-device | 6 | 18 s |
| site-view | 13 | 142 s |
| reading-device | 16 | 80 s |
| a085-pages | 37 | 131 s |
| launch-device | 8 | 73 s |
| words-after | 5 | 89 s |
| words-cards | 6 | 43 s |
| words-device | 5 | 56 s |
| words-list | 16 | 148 s |
| words-readings | 1 | 13 s |
| work-cards | 3 | 187 s |

**The upgrade cell**, build 14 updated in place: the device's name, a document and its unsaved line, a book, a Review later item, and a word with its answers and its next review were all there after the update. Android's accessibility tree left out four of these for 10 s each (the document, the unsaved line, the shared item and the word), while the page showed them.

The device log has one `--- adb lost` line, at the restart of the device that locked-sync's second unit makes on purpose.

## The owner's phone check

Nothing was said about a phone for this build. It holds nothing back: the owner publishes, then updates their own phone ([why](releasing.md#the-owners-phone-check)).

## Not run

- **The other cells** (phone sideways, tablet upright and sideways) and the long suites (the hourly worker, stays-alive, responsive, refused notifications). They run when the app's own code changes; they last passed for build 14, on the same code.
- **The translators' page in Settings, as a0.8.10 draws it**, was not opened by hand on a device. Parseh's own tests hold it in a browser at a phone's width.
- **What no check on this computer covers** ([the list](phone-check.md#what-nothing-covers)):
  - the update through a phone's own installer, with the owner's signing key, on an ARM phone; a practice pack kept over an update; a phone's own speed;
  - on a device: a look-up in a dictionary of its real size, a text glossed on the device, a translation asked for in a book's reader, a film's sound as heard;
  - the emulator's keyboard typing into the build under check: words-list and reading-device open and close it, but their letters go straight into the page; only the upgrade cell types through it, in the previous build;
  - a phone's own keyboard and gesture bar, a share from the owner's own apps, a real microphone and camera and a recording played back, a phone's battery rules, a real Wi-Fi and a computer leaving it;
  - a word asked of the real Dehkhoda site: the site view was checked on a stand-in only.
