# Android validation for a0.8.5-rc3

Parseh's third candidate for a0.8.5 was checked in the app on 21 December 2026, only where rc3's four changes reach. The owner's rule applies as for rc2. Each check ran once and none was red.

All results come from Google's Android 16 x86-64 emulator: a Pixel 7, upright, port 5564, API 36, software graphics. No result comes from a phone. Nothing was signed, pushed, tagged or published. Everything not run again here stands as [rc2's record](validation-a0.8.5-rc2.md) has it.

## The candidate

Parseh built `parseh-a0.8.5-rc3.zip` at `e0ecaddef0a0d062cf3f573fb2a36b7800c44d72` (`a085-int`, not pushed), SHA-256 `cffabf947512a099d5511803b9cbd5f43ab754f84d41d02a40564d20618be297`. Parseh's report is the "After rc2" section of `Parseh/TODOs/IMPLEMENTED-a0.8.5-integration-2.md`.

The APKs were built as rc2's were, from a disposable clone of `a085-app` at `768b536`. `parseh.lock` still names a0.8.4, and the build number is 10.

| Item | Result |
|---|---|
| Unsigned candidate | `build/candidates/a0.8.5-rc3/parseh-android-a0.8.5-rc3-10-unsigned.apk`, `a0.8.5 (10)`, 262,419,133 bytes, SHA-256 `e7950d408116b19208cdadd371fe9c19ec72f02588a6d48aadc37f8812418f0a`. Not signed. |
| Debug APK (the device checks) | 263,512,748 bytes, SHA-256 `a6a301dde66a9121cbc8487e1b441f8c74584d80a22774fd71e00202fb99f98f` |
| Host checks run | The zip inside the APK has rc3's SHA-256. 16 KB zip alignment and 16 KB ELF alignment (230 libraries) pass. The provisional identity (`a0.8.5 (10)`) passes. |
| Logs | `build/candidates/a0.8.5-rc3/logs/` |

## The compound mended (Parseh's `1ae757b3`)

rc2's fault, a TypeError in the cloud of a compound's piece, is gone. The raw line of `--only words-cards`:

```
دادم's cloud after the answer: 'سفارش دادن · verb order The word alone دادن · verb give IN THE DICTIONARY سفارش دادن verb past داد to order (food, goods) taught Wiktionary, extracted by kaikki.org (wiktextract) · CC BY-SA 4.0 From t'
PASS: both pieces marked ['سفارش', 'دادم']; a touch says 'سفارش دادم — to order'; after the answer دادم opens سفارش دادن, both pieces marked
```

## The checks, each once

| Check | Result |
|---|---|
| words-cards | exit 0, 6 PASS. The Persian line passed as for rc2: before, "ketāb-e man bā ___ bozorg šoru' mi-šavad."; after, "… harf-e …" (Parseh's `eb3c294b`). |
| words-list | exit 0, 16 PASS: "Study: Studying: your set Colours: 2 words, 1 new." (Parseh's `e0ecadde`) |
| a085-pages | exit 0, 35 PASS, ending with "a0.8.5's pages on the device". It is the whole-page guard, with one look added, below. |

The device log had no `--- adb lost` line.

**The app's checks mended:**
- **words-list.** It now wants the set counted whole: "Studying: your set Colours: 2 words". rc2's line, "1 word", was the fault rc3 mends.
- **a085-pages, a new look (Parseh's `49fe4e0b`).** On the Italian pair's page, in the app's mobile mode, the check opens every fold. It wants each fold's first line below its title. Each fold's summary ends a few pixels above its first line:
  ```
  PASS: the pair's page, 3 folds opened, each first line below its title: 'Italian, its meanings shown in English C' 1705→1713; 'Where the levels come from' 2047→2053; 'A machine’s reading · Get the translatio' 2337→2343
  ```
  - The folds are opened by script, not by touch.
  - The Persian pair's own fold ("Persian, its meanings…") was not looked at. It is drawn by the same rule.

## Not run

Everything that rc2's record lists as not run is still not run. These were also not run again on rc3:
- words-device, words-readings, words-after and sync-device. They passed on rc2, and rc3's changes do not reach them.
- The "sound from KaamelDict" mark, which is still a NOTE: not reached on the device.
- The tablet, and the phone held sideways.

A real phone and signing are the owner's.
