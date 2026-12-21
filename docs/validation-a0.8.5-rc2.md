# Android validation for a0.8.5-rc2

Parseh's second candidate for a0.8.5 was checked in the app on 21 December 2026, only where rc2's changes reach, by the owner's rule for this release: "try to keep it to only the test strictly relating to things that have been touched by these edits … just try to be smoother about it". Each check ran once. A red was rerun alone once. A red from Parseh is reported, and the app works around nothing. A red of the app's own check that expected the old page is mended in the check.

Every result below comes from Google's Android 16 x86-64 emulator: a Pixel 7, upright, port 5564, API 36, software graphics. No result comes from a phone, and nothing was signed, pushed, tagged or published. rc1's record is [validation-a0.8.5-rc1.md](validation-a0.8.5-rc1.md).

## The candidate

Parseh built `parseh-a0.8.5-rc2.zip` at `1f8fe69ce8ab340015d9767b1dfa5a8982f8db1f` (`a085-int`, not pushed): 27,049,731 bytes, SHA-256 `176e941a472ffd59753a586892da3a3885d699a6f6c61be7b386dbe10a94e5bf`. Parseh's own report is `Parseh/TODOs/IMPLEMENTED-a0.8.5-integration-2.md`. rc2 holds `PACK_RULES` 6.

The APKs were built as rc1's were: the `provisional` build type, through `-PparsehArchive`/`-PparsehSha256`, from a disposable clone of `a085-app` at `20d14f9`, with the wheelhouse `wheels-cp312-1`. `parseh.lock` still names a0.8.4, and the build number is 10.

| Item | Result |
|---|---|
| Unsigned candidate | `build/candidates/a0.8.5-rc2/parseh-android-a0.8.5-rc2-10-unsigned.apk`, `a0.8.5 (10)`, 262,417,081 bytes, SHA-256 `84119312e797287aaaa8f35c83a2ed646d3b0e0cb0fdb970b2c0352584cf9ea9`. Not signed. |
| Debug APK (the device checks) | 263,510,696 bytes, SHA-256 `92630717bb986f5c88fbcea50a3b16272cf178199382aea1cef3e2ad6f9452af` |
| Host checks run | The zip inside the APK has rc2's SHA-256. 16 KB zip alignment and 16 KB ELF alignment (230 libraries) pass. The provisional identity (`a0.8.5 (10)`) passes. |
| Logs | `build/candidates/a0.8.5-rc2/logs/` |

Nothing in rc2 asked a change of the app's native code. The list of sounds is fetched by Parseh's own Python on the device, and a sentence of your own syncs through Parseh's sync.

## Android's back, the first thing asked

On rc1, Android's back left the page instead of closing three sheets: a word's readings in the study page's line, and the ⚙ Vocabulary list in a book and in a video. rc2 mends it on the device. The raw lines of `acceptance.py --only a085-pages`, first run (exit 0):

```
PASS: Android's back closes a word's readings in the study page's line, /words/fa-en/study staying
PASS: Android's back closes the Vocabulary list of /books/persian/multi-fa/reader/, /books/persian/multi-fa/reader/ staying
PASS: Android's back closes the Vocabulary list of /youtube/v/persian-words-b2c3d4/, /youtube/v/persian-words-b2c3d4/ staying
PASS: a0.8.5's pages on the device
```

## a0.8.5's pages, extended for rc2: [pages-a085](../tests/android/pages_a085_device.py)

All the touches are real, and back is Android's own BACK key. Parseh's fixtures, by their test scripts in a detached worktree at `1f8fe69c`:
- `words_translit_harness.py` and `words_guess_harness.py`: the Persian pair;
- `words_list_harness.py`: the Italian pack;
- `vocab_harness.py`: the books and the videos.

The final run had 34 PASS lines and ended with `PASS: a0.8.5's pages on the device`.

- **rc1's parts, again:**
  - the Words bar ("Words · Persian", "Your words", "Study", with ← and ⌂);
  - Written | Spoken (kenārat → kenāret), kept across a reload;
  - the readings sheet, ending at 616 against the gesture bar's 891;
  - «Vocabulary» first in the ⚙ panel's first theme, in the reader and the player, ending at 848;
  - a touched word lights its place.
- **The card's part of speech:** "noun".
- **The guess.** kār-e is drawn in italic. Touched, its sheet says "A guess: the ezafe is the parse's, not written in the sentence" and ends at 612. Back closes it, the page staying.
- **What to study.** Change… opens it. Its 6 controls end at 877 against 891. Back closes it, the page staying.
- **A sentence of your own**, added on the device:
  - «Il cane mangia il pane.» / «The dog eats the bread.» was typed, and Show the words proposed cane and pane.
  - A word's sheet (9 controls, ending at 877) closed with back, the page staying.
  - mangia was tied to "eats", with "to eat" typed as its meaning, then Done and Save. The list said "mangia — to eat".
  - The pair's page said "Your sentences (1)". Studying, mangia came first, in this sentence.
  - The card's ⓘ said "Your own sentence", and back closed it.
- **+ Add's sheet.** Its door, "add a sentence of your own…", goes to `/words/it-en/sentences/new?from=study`. Its 5 controls end at 877, and back closes it.
  - This sheet focuses a field, so the soft keyboard comes up. Android's first back only puts the keyboard away. The check does that first.
- **The list of sounds (KaamelDict)**, in Settings → Reading help, Persian:
  - The row read "Sounds of words the dictionary lacks · KaamelDict · 10 MB" with Get.
  - Get, touched, then "Get · 10 MB" in its sheet, fetched the list from the network and built it on the device in 32 s: "✓ 12 MB" with Remove.
  - Remove asked first ("… It is 10 MB to download again"). Then the row could be fetched again.

**Not reached by the check: the mark "sound from KaamelDict" in a look-up sheet.**
- The Persian book's and videos' vocabulary words carry sounds of their own, so the list fills none there.
- On the "Persian unglossed" video, whose words carry no sound, a touched word opens its gloss cloud. The cloud's "dictionary" does not reach a dictionary look-up the check can read, and in the app the player's `#dictmode` is not drawn.
- Parseh's `tests/sound_list_pages.mjs` drove the mark in a phone-sized browser (390 and 320 px). On the device it was not seen.

## The device checks rc2's pages reach, each once

| Check | First run | After |
|---|---|---|
| pages-a085 | exit 0, 34 PASS | |
| words-device | exit 0: "…deleted the practice pack in a sheet (… 188 KB freed.), progress kept, Get it from bruno-kubuntu offered, not brought back by a sync, and got again" | |
| words-readings | exit 0: "the pack's machine reading on the press, credited, with no translator in the app" | |
| words-after | exit 0: "a silent computer, given up at 30.7 s …" | |
| words-list | red: `('parola000', 'Studying: your set Colours: 1 word.')` | Mended in the check, then exit 0, 16 PASS: "Your words, forgetting, a reset and a set on the device" |
| words-cards | red: `ketāb-e man bā ___ bozorg šoru' mi-šavad.` | Mended in the check. Then red on the compound, from Parseh (below), twice. |
| sync-device | exit 0: "Settled by sync showed both decisions and Put this device's back restored the text" | |

The device log had no `--- adb lost` line.

**The app's checks that expected the old page:**
- **words-list.** rc2's study line adds the choice's count: "Studying: your set Colours: 1 word." The check accepts the count.
- **words-cards, the Persian line.** Since a0.8.5 the parse's ezafe in the pack's table is said as a guess: `ketāb-e man`, the owner's yes of 21 December, as in Parseh's `tests/app_words_ezafe.mjs`. The check wants it, and wants it marked as a guess. The written ezafe stays harf-e after the answer, which passed.
- **words-cards, the compound's cloud.** The check now also knows a0.8.5's clouds for a piece with no translation of its own, and for a word only a list of sounds says.

## Parseh's fault: a compound piece's cloud fails

After the answer, a touch on دادم of «من دیروز آن را برای او سفارش دادم.» (`tests/words_bridge_harness.py`'s pack) shows in its cloud: "TypeError: expected string or bytes-like object, got 'set'". On rc1 it opened سفارش دادن.

It is the same on a computer, with no app:
```
python3 tests/words_bridge_harness.py build $T && python3 tests/words_bridge_harness.py serve $T 7731
curl -s -X POST -H 'Content-Type: application/json' http://127.0.0.1:7731/words/api/look --data '{"code":"fa","gloss":"en","text":"دادم","key":"","closed":"","card":{"key":"دیروز","trans":"yesterday"},"compound":"سفارش دادن","sentence":"من دیروز آن را برای او سفارش دادم."}'
→ {"ok": false, "error": "TypeError: expected string or bytes-like object, got 'set'"}
```

The cause, as read:
- In `lib/wordspage.py`, `look_word`'s parameter `mine` (a sentence's ref, a string) is reused at line 1686, in the compound branch: `mine = set()`.
- Line 1707 then passes that set to `wordsentences.filed_by_ref`, whose `re.fullmatch` raises.

It was reported to Parseh's coordinator with this way to see it. The traceback is in `logs/repro-look-serve.out`.

**A question reported, not a red:** a set of two words (parola000, and arancione added through Add a word) shows on its card as "Colours · 2 words · 2 not studied yet". Studying it says "Studying: your set Colours: 1 word."

## Not run

- **The tablet, and the phone held sideways.** Only the phone upright ran. The rest is left under the owner's rule.
- **The release check's other suites** were not run, because rc2's pages do not reach them: locked sync, shares, imports, the bridge, responsive, launch-device, platform, stays-alive, answers and work cards.
- **A sentence of your own crossing a sync** (`wordsent:<pair>/<id>`): no device check carries the new unit kind. sync-device passed on its documents.
- **Another sentence** on Choose the meaning was not touched.
- **The Arabic, Hindi, Chinese and Japanese lines** (a note under an Arabic line, a word never broken across rows) were not driven on the device.
- **The "sound from KaamelDict" mark** in a look-up sheet (above).
- **A real phone, and signing.** These are the owner's.
- **rc3**, if it comes, is not covered here.
