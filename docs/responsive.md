# How quickly Parseh answers on Android

`acceptance.py --only responsive` ([responsive.py](../tests/android/responsive.py)) is the check. It fails when:
- a cold start draws its first page after 6 s;
- a tap, back or home takes over 1 s to paint the next page;
- the same takes over 2 s while a sync runs.

It grants notifications first, because the first sync asks for them: Android's back answers that question box, not the page under it. Debug builds log each start phase under the `ParsehTiming` tag. When `no_backup/measure/on` exists, the engine also writes every request's timing, and a dump of every Python thread when a request takes a second or more ([android_measure.py](../app/src/main/python/android_measure.py)).

Two emulators are used: a plain API 36 emulator, and the same emulator held to two CPUs (`systemd-run --user --scope -p CPUQuota=200%`, 4 cores, 6 GiB). The slowed one stands in for a slower device. Let it settle for two minutes after booting: the first runs on a freshly wiped emulator came out 3 to 5 s slower.

## Parseh a0.7.2 and a0.7.3 (build 4 shell), 1–2 December 2026

| | a0.7.2, plain | a0.7.2, slowed | a0.7.3, plain | a0.7.3, slowed |
|---|---|---|---|---|
| Cold start, first page drawn | 1.2 s | 4.6–5.4 s, some at 16–24 s | 0.99–1.21 s | 4.2–5.6 s |
| Tap, back or home, idle | | median 133 ms | 45–81 ms | 41–446 ms |
| The same, during a sync | | median 137–149 ms | 41–73 ms | 49–117 ms |
| The same, during a job sent to a computer | | | median 49 ms, worst 66 ms | median 65 ms, worst 506 ms |
| The same, during a 300-chapter book import on this device | | | median 209 ms, worst 1.13 s | median 1.5 s, worst 5.3 s |
| A 30-chapter Persian book, shelf to reader | | | 65–177 ms | 73–318 ms |

On a0.7.2, the long starts and the slow hub came from the Nastaliq web font. Switching to it held the page's renderer for 6 to 15 s. From a0.7.3, the app's pages never load that font. The Persian labels on the hub use a 5 KB face of pre-shaped words, and the app does not offer a book's fourth level.

The import row is the exception. While the device itself unpacks a book and builds its reader, the engine answers more slowly. On the slowed emulator, every visit to the book add page during the import started the unpacking again: there were ten "Unpacking" records at once. Parseh fixed that in a0.7.4.

**a0.7.4** (2 December 2026) fixes the repeated unpacking. In the same loop on the slowed emulator, `/__work` showed one "Unpacking" record, and the 300-chapter import took 89 s instead of 460 s. Taps during it took a median of 1.0 s and at worst 4.9 s, because the engine is busy building the reader. On a0.7.4 the check passed on both emulators: cold starts took 1.08–1.15 s plain and 5.05–5.53 s slowed.
