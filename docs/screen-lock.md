# Screen-off sync in Parseh for Android a0.7.1 (2)

## Reproducing the original report

On a Pixel 7 emulator running the tagged build 1 test APK, a paired computer served a 24 MiB film in real 1 MiB chunks. We locked the screen after the first chunk reached private storage. The transfer continued briefly. At 30.4 seconds the engine PID was gone. The screen was still asleep, there was no foreground service, and the device had retained 11 MiB. The release archive in both the Android APK and the disposable computer matched the lock at `ed79a9f9c32e7631eb9287d3b6d7556de1314b6f0cfdb606d67f4841008416ff`. [Parseh release](https://github.com/parseh-io/Parseh/releases/tag/a0.7.1)

## What changed since the brief

| Claim checked against the inputs | What the code does |
|---|---|
| Build 1 service and 30-second grace | At Android commit `7bd62b9`, manifest line 41 declares the private bound `:engine` service. MainActivity lines 435–439 give up the last UI binding after 30 seconds. EngineService line 81 explicitly kills its own process on service destruction. Under a sole UI binding the grace therefore ends the transfer even on a device with ample memory. |
| Splash on return | Build 1 MainActivity lines 128–145 start a new binding and show “Starting Parseh…” before finding out whether the old engine survived. Build 2 reuses the warm binding, asks the engine whether startup is actually under way, and preserves the WebView. A restarted engine can reclaim the same port. Its fresh launch key still requires a fresh cookie. |
| Mobile sync status | At Parseh tag `a0.7.1`, `serve.py` lines 1967 and 1985 declare two POST routes. The devices state route returns device and pairing information. The overview route includes `status` along with shelf and rule data. Its top-level `running` means the scheduler thread is alive. A partner's pull changes its own state to idle before the calls-only device uploads. Downloading a single omitted recording or film goes through a separate in-memory queue in `syncheavy.fetching()`. Using either value alone gives a wrong foreground lifetime. [Released routes](https://github.com/parseh-io/Parseh/blob/a0.7.1/serve.py#L1967) · [Overview](https://github.com/parseh-io/Parseh/blob/a0.7.1/lib/devicespage.py#L182) · [Pull and push](https://github.com/parseh-io/Parseh/blob/a0.7.1/lib/syncexchange.py#L1418) |
| Jobs and resumption | The bridge at line 75 does use the authenticated GET `/__jobs/list`. A job sent from here can be waiting or taken. A waiting offer can survive a lost reply. The released transfer protocol retains a partial file and asks for its next offset. A chunk still in flight at process death can be requested again. [Jobs API](https://github.com/parseh-io/Parseh/blob/a0.7.1/lib/jobsdoors.py#L698) · [Partial files](https://github.com/parseh-io/Parseh/blob/a0.7.1/docs/sync.md#L1229) |
| Hourly worker | Build 1 SyncWorker lines 58–60 allow 90 seconds for startup and nine minutes for a sweep. Releasing the last binding can then terminate Python. Build 2 runs the hourly work in the same engine as an interactive sync and removes both shell deadlines. |
| Release state | Build 1 was published on 28 November. Its upright-tablet Markdown waiver names exactly build 1 and its digest. Build 2 uses the same Parseh release and has its own test and publication gates. [Published build 1](https://github.com/parseh-io/Parseh-android/releases/tag/android-a0.7.1-1) · [Build 1 waiver](https://github.com/parseh-io/Parseh-android/blob/android-a0.7.1-2/.github/release-waivers.json) |

In build 2 the Activity reuses its binding and checks the endpoint's launch key before showing the document. Its `onStop()` moved to line 462 and shares the engine's 30-second idle grace. The engine decides when to protect transfers. The real bridge and released pages still use the existing launch cookie and job route. [Reconnect](../app/src/main/java/io/parseh/app/MainActivity.java#L143) · [Activity stop](../app/src/main/java/io/parseh/app/MainActivity.java#L462) · [Grace constant](../app/src/main/java/io/parseh/app/EngineService.java#L25) · [Engine observer](../app/src/main/java/io/parseh/app/EngineWork.java#L144)

## Engine lifetime

An active transfer promotes the existing private EngineService to a started foreground service of type `dataSync`. Its low-importance ongoing notification names the computer. Tapping it opens the mobile **Your computers** page. Local byte transfer also takes a bounded partial wake lock, because foreground service priority alone does not keep the CPU running with the display off. Reaching idle removes the notification and releases the wake lock. A finished-job notification has its own channel and destination.

Builds 1 and 2 observed a0.7.1's transfer callbacks, per-partner locks, heavy-file partials and sent-job journal from the shell. **From build 3 (Parseh a0.7.2)** the engine reads Parseh's own work door instead. Once the server is ready the engine keeps one long poll open, `GET /__work?after=<cursor>`, which Parseh holds for up to 20 seconds until something changes. A busy snapshot keeps the foreground service; an idle one releases it. A device's sync is one record from its pull through its send, a heavy-file fetch stays busy while it saves and verifies, and a job taken by a computer stays busy until its result is ready there. The ongoing card names the partner (“Parseh is syncing with Desk”, “Parseh is fetching a file from Desk”, “Following work on Desk”) and its text gives the direction, shelf title, item count and bytes, for example “Receiving A Book Far Away · 3 of 12 · 1.0 MiB of 8.0 MiB”, with a progress bar. Other concurrent work is counted beside it. **From build 4 (Parseh a0.7.3)** every record of `/__work` has a card: the first on the ongoing card, each other on a card of its own, tagged by the record and posted again before it expires, so a card never outlives a process that died. Sync and file transfers lead, then jobs sent to and followed on a computer, then work on this device. A record with a total has a counted bar; one without has an indeterminate bar, and its text names the stage, for example “Working on Draw the LaTeX of … · drawing 8 of 12… · 7 of 12”. Work on the device itself (`phase: "here"`: a book or video brought in, a reader built, a speech pack fetched) takes Parseh's own sentence as its title (“Adding Long Farsi”), its stage as its text, and returns to Parseh as it was when tapped. The channel is now called “Work in progress”. [Work cards test](../tests/android/work_cards.py) While the app is on screen the page sends `ParsehApp.busy(record)` and `ParsehApp.idle()`, and the card uses the page's own line; protection still follows the snapshot, because the page stops watching when the screen locks. Updates are drawn at most once a second. If the door cannot be read, the engine tries again after 2.5 seconds and a stale card expires after 30 seconds when no engine sync is in progress. Readiness at start asks `GET /__ready` and waits for `{"ok":true}`. [Engine observer](../app/src/main/java/io/parseh/app/EngineWork.java)

Android requires the foreground-service permissions for the declared type on API 34+. The shell supplies both manifest permissions. Posting the ongoing service notification does not ask the user for notification permission. With permission refused, Android's **Active apps** list still shows the service. [Android service types](https://developer.android.com/develop/background-work/services/fgs/service-types) · [Notification permission](https://developer.android.com/develop/ui/compose/notifications/notification-permission)

This APK targets API 36. On Android 15+, background data-sync foreground services share six hours in 24 hours. Bringing the app to the foreground resets the budget. On timeout the engine removes its notification, releases its lock and stops. A fresh engine resumes from Parseh's saved chunks at the next permitted opportunity. There is no boot receiver that starts a data-sync foreground service. [Android time limits](https://developer.android.com/develop/background-work/services/fgs/timeout)

An ordinary hourly tick does not grant an exemption from Android 12+'s restrictions on starting foreground services from the background. The worker binds the engine under its scheduled network constraints. A permitted foreground engine can continue after the worker's window. If Android denies promotion it can finish inside the existing job or resume at the next permitted run. With notification permission the engine shows the same ongoing card during its bound transfer and removes it at idle. The card expires within 30 seconds if the process dies before cleanup. Android 16 also applies JobScheduler quota to long-running WorkManager jobs. [Background starts](https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start) · [Long-running work](https://developer.android.com/develop/background-work/background-tasks/persistent/how-to/long-running)

## Emulator checks

The acceptance runner installs the debug APK on a disposable API 36 emulator and starts a second Parseh from the archive inside that APK. Six books and six films carry 48 MiB of media in 36 files. The test paces actual authenticated chunks and compares file digests on both shelves. It checks Android’s foreground-service record, the ongoing card and the transfer wake lock with the emulator display asleep. The same WebView document and unsaved field must survive unlocking. For an actual engine death, the test first asks Android to kill background processes. If Android spares the active foreground engine, the debuggable app’s own UID terminates that PID. Reopening alone must resume at the durable offset. [Locked-screen test](../tests/android/locked_sync.py) · [Individual fetch and upload](../tests/android/transfer_directions.py)

The API 35+ foreground-timeout diagnostic runs on a separate fresh emulator. It temporarily sets a 45-second budget, requires an Android system timeout event, checks service and notification removal, then reopens Parseh and verifies all 36 MiB of a film. The emulator’s setting is restored on exit. Android can continue to report an exhausted budget after a quick return while the bound app is already exchanging data. [Timeout diagnostic and command](../diagnostics/screen-lock/timeout.py)

### Results on Android 16

| Check | Observation |
|---|---|
| First sync | The Pixel 7 and Pixel Tablet in both orientations were still receiving authenticated media chunks more than 203 seconds after locking. All 36 files matched the computer, both shelves showed the imported units, the notification cleared, and the original editor and field survived unlocking without a startup splash. |
| Notification permission and tap | With permission denied, the sideways Pixel 7 showed the process in Android's Active apps record during the foreground exchange and had no drawer entry. With permission granted the ongoing card opened **Your computers**. |
| Individual fetch and device upload | A 16 MiB omitted file was still arriving 66.9 seconds after lock. A separate 16 MiB upload was still sending at 68.0 seconds while the release's partner status said idle. The foreground service and partial wake lock were present during each transfer and cleared at completion. Each file matched at both ends. |
| Reclaimed engine | On reopen the first new request continued at the durable offset. Observed cuts included 1, 2, 3 and 5 MiB in a 12 MiB film. A request in flight at the instant of death can repeat. |
| Hourly in the background | Android refused foreground promotion on all four API 36 emulators. The worker still completed 40 MiB in one eligible scheduling window on each. The two upright runs took 681.5 and 681.8 seconds. Separate 10 MiB scheduled transfers showed and cleared the ordinary quiet card with permission granted, and completed without a drawer entry with permission refused. The hourly tests used emulated charging with the screen off. |
| Remote job | A queued job waited without a foreground service. Android showed the computer name while the accepted TeX job ran. A concurrent file transfer updated the same notification. The result arrived while locked and generated its own completion notification. A remote recording waiting for a person released the service. |
| Eligible hourly engine across a scheduler timeout | An hourly worker started while the app was visible. After 39.1 seconds locked and 8 MiB committed, Android stopped that worker with reason 3. WorkManager started a replacement 39 milliseconds later. The same engine PID, foreground service, quiet notification and CPU wake lock survived. The last new chunk arrived 28.1 seconds after the stop. All 16 MiB matched with no repeated committed offset. [Repeat this test](../diagnostics/screen-lock/handoff.py) |
| Background hourly worker interrupted | Android refused foreground promotion and delivered a real scheduler timeout during a paced transfer. The receiver had 20 MiB on disk and the next 1 MiB reply was still in flight. WorkManager restarted it 0.624 seconds later and requested that same uncommitted offset. All 40 MiB matched and the notification cleared, without another hourly tick or opening Parseh. This 104.6-second focused run used shorter pacing. The upright-phone CI gate delivers its timeout after 615 seconds. |
| Android dataSync timeout | With the system budget reduced to 45 seconds, Android logged the timeout and the engine and card disappeared 41.2 seconds after lock. The device retained 14 MiB. Opening the app completed the 36 MiB film with matching bytes and no repeat of a committed offset. On immediate return Android still refused foreground promotion. The app's visible binding completed the transfer and its quiet card cleared at idle. |

## Startup, idle memory and battery

One Pixel 7 emulator ran build 2, build 1, build 1 and build 2 in that order, with the other local emulators stopped. It used Android 16, WebView 133.0.6943.137, four virtual cores, 3,584 MiB of RAM and a 1080 × 2400 display at 420 dpi. Each round used a fresh app data directory, primed the installed tree, then measured three force-stopped starts and three six-second locks. Time runs from the Activity's `onStart` to a visible mobile page with its splash hidden and a successful authenticated loopback request. This includes the verification probe. [Measurement script](../diagnostics/screen-lock/measure.py)

The idle check locked the screen for 120 seconds with simulated charging disconnected. Android's proportional set size includes the UI, the private engine and the renderer attributed to the package. Android BatteryStats gives a modeled UID estimate. Physical battery drain on the owner's hardware needs a device measurement.

| Pixel 7 measurement | Build 1 | Build 2 |
|---|---:|---:|
| Return after a six-second lock, median of six (range) | 73.5 ms (61–100) | 67.5 ms (62–80) |
| Cold start after force-stop, median of six (range) | 7.64 s (7.59–18.34) | 12.90 s (7.52–17.93) |
| Return after 120 seconds idle, two readings | 855, 877 ms | 901, 866 ms |
| Total PSS while visible, mean of two | 286,282 KiB | 285,211 KiB |
| Total PSS after eight seconds locked, mean of two | 288,964 KiB | 288,134 KiB |
| Total PSS after 65 seconds locked, mean of two | 173,442 KiB | 173,429 KiB |
| Engine PSS at eight seconds / 65 seconds | 113,034 / 0 KiB | 111,892 / 0 KiB |
| Estimated charge over 120 seconds, two readings | 0.00183, 0.00179 mAh | 0.00183, 0.00185 mAh |

Both builds showed two clusters of cold starts around 8 and 18 seconds. Build 2 had one extra slow sample. Cold startup showed no measured improvement. All four idle samples ended with the engine gone and no transfer wake lock. Mean estimated charge increased by 0.00003 mAh, from 0.00181 to 0.00184 mAh. Two emulator samples per build cannot establish a battery regression or parity on physical hardware.

Build 2 keeps the **30-second idle grace**. Holding Python for minutes would keep about 109 MiB of engine PSS allocated longer, and Android can reclaim an idle process. A six-second return kept the live page. An exchange in progress independently kept the engine alive for several minutes of screen lock. The benchmark APK digests were `fba6803ad2a0dbbbe0cd9c05bd73abdd0ef937d3de6fecd0e4250805a77734a5` (tagged build 1 debug) and `9d9fb7b8b02a903577a3f6c397fdbe63079f96dea44a6129c1ac7191470b5e18` (build 2 debug at `e84e189`). Later build 2 commits updated the acceptance tests and documentation.

A second Pixel 7 measurement isolated sustained idle. Each run selected hourly Wi-Fi, primed a fresh install, locked the screen, waited 65 seconds for the engine to exit, then reset BatteryStats. For the following five minutes the test sent no commands to the device. The table gives all four readings in execution order.

| Build | Modeled UID charge, mAh | UI and renderer PSS at start → end, KiB | UI process CPU time |
|---|---:|---:|---:|
| 1 | 0.0000570 | 169,613 → 174,166 | 20 ms |
| 2 | 0.0000900 | 201,516 → 204,168 | 10 ms |
| 2 | 0.000518 | 204,372 → 209,146 | 50 ms |
| 1 | 0.000197 | 198,230 → 206,310 | 20 ms |

Android recorded the full five minutes screen-off in every round. The engine stayed gone throughout, and the scheduled hourly job never ran. The runs showed zero service wake locks and zero foreground service time. Build 2's modeled charge was higher in both adjacent comparisons. Its two readings also differed by a factor of 5.8. The sustained-idle readings do not establish equal or lower memory or battery use across builds.

Both versions kept just the Activity process and its WebView renderer. In the first pair, 26,700 KiB of the 30,002 KiB end-PSS difference was attributed to code mappings. In the reverse pair the total difference was 2,836 KiB, including 2,508 KiB of code, 8 KiB of Java heap and −4 KiB of native heap. Comparing build 1 with itself gave a 32,144 KiB difference. These readings identify where Android charged the memory. The effect on a physical device remains unverified.

## Hosted release preflight

Two CI builders produced identical unsigned APKs. All four installed-app configurations finished the locked-screen scenarios, including the 40 MiB hourly transfer in 681.6–682.7 seconds. All four also exposed an obsolete test that required a live same-origin document to disappear after an engine restart. The revised check requires a new engine PID, the original Activity, the jobs page and a fresh authenticated response. It passed on an API 36 Pixel 7. A second engine kill during a Studio edit preserved the live document and unsaved field. The old and absent cookies both received HTTP 403 after each restart and the new key received HTTP 200. [Preflight run](https://github.com/parseh-io/Parseh-android/actions/runs/46229071140) · [Revised restart test](../tests/android/platform_doors.py#L234)

Markdown intake also failed in all four preflight jobs. The sideways tablet reported a JavaScript error reading index zero after the picker returned. The other three jobs timed out waiting for the import row. The build 1 waiver names a different tag and digest. [Sideways tablet](https://github.com/parseh-io/Parseh-android/actions/runs/46229071140/job/141241875256) · [Upright tablet](https://github.com/parseh-io/Parseh-android/actions/runs/46229071140/job/141241875232)

## Tagged candidate

Tag `android-a0.7.1-2` identifies Android commit `05518a3e34df4dceeca38fe78b6884911262f86f`. Both hosted builders and two independent local checkouts produced the same 177,119,433-byte unsigned APK, SHA-256 `19bc6b98021db989c20c7a9bb5ba73bade2c8498ae145a3a64f82efc5f9023f0`. The APK identifies itself as `io.parseh.app`, version code 2, `a0.7.1 (2)`. Its embedded release ZIP matches the original lock. The local debug APK is byte-identical to the build 2 benchmark APK. ZIP alignment and all 226 native libraries passed the 16 KiB checks. Lint reported ten warnings and zero errors. GitHub created the owner-signing draft with the compared digest. [Tagged CI](https://github.com/parseh-io/Parseh-android/actions/runs/46232064888) · [Signing and testing on the owner's phone](releasing.md#sign-and-publish-the-apk)

All four tagged emulators passed the screen-lock scenarios. Each restored the live page after a locked first sync, matched all 36 files, completed the separate fetch and upload, and resumed at the durable offset after deliberate process loss.

| Tagged emulator | Last first-sync chunk while locked | Resume offset after kill | Time for 40 MiB hourly sync |
|---|---:|---:|---:|
| [Pixel 7 upright](https://github.com/parseh-io/Parseh-android/actions/runs/46232064888/job/141250557200) | 204.8 s | 3 MiB | 687.3 s |
| [Pixel 7 sideways, notifications refused](https://github.com/parseh-io/Parseh-android/actions/runs/46232064888/job/141250557235) | 204.0 s | 1 MiB | 683.1 s |
| [Pixel Tablet upright](https://github.com/parseh-io/Parseh-android/actions/runs/46232064888/job/141250557174) | 203.6 s | 4 MiB | 682.6 s |
| [Pixel Tablet sideways](https://github.com/parseh-io/Parseh-android/actions/runs/46232064888/job/141250557231) | 204.0 s | 4 MiB | 682.1 s |

On the upright phone the runner triggered a real scheduler timeout after 616.9 seconds. The receiver had committed 36 MiB and was waiting for the chunk at that offset. Android automatically started a second worker and completed the film in the same hourly period, with every committed byte retained. This was the path in which Android refused foreground promotion.

**Public release is blocked.** Every matrix cell failed the Markdown intake check. The sideways phone reported a JavaScript exception and the other three timed out waiting for the file row. The sideways tablet also failed to find the film fixture in the system picker, then lost reliable WebView and ADB access, leaving later integration and platform checks incomplete in that job. The other three cells passed the renewed-key WebView recovery check. The existing waiver applies only to build 1. The draft remains available for the owner's private signing and phone test.

An independent run of the original tagged suite on a fresh sideways Pixel Tablet completed the film and subtitle import, channel import, paired sync and background job, notification tap, camera, microphone, video fullscreen, keyboard and renewed-key WebView checks. Its one failure was Markdown import. In a separate real Downloads picker with 50 files, the corrected runner located a file above the current viewport and the WebView read its exact name and contents. The original runner could scroll only toward later files. [Picker helper](../tests/android/bridge_acceptance.py) · [Retest of the original candidate APKs](https://github.com/parseh-io/Parseh-android/actions/runs/46236089995)

The retest verified the original candidate digest. **Every device again passed every screen-lock check**, along with film and channel import and live WebView reauthentication. The sideways tablet completed its full suite with Markdown as its sole failure. Markdown failed on all four. The sideways phone also returned from the native multiple-file picker before the test selected its second file. That same APK passed the multiple-file check on this profile in the original tag run. GitHub skipped the acceptance receipt. No build 2 waiver was applied. [Upright phone](https://github.com/parseh-io/Parseh-android/actions/runs/46236089995/job/141262406859) · [Sideways phone](https://github.com/parseh-io/Parseh-android/actions/runs/46236089995/job/141262406840) · [Upright tablet](https://github.com/parseh-io/Parseh-android/actions/runs/46236089995/job/141262406891) · [Sideways tablet](https://github.com/parseh-io/Parseh-android/actions/runs/46236089995/job/141262406844)

A focused repeat of the current runner on a fresh sideways API 36 Pixel 7 with notifications denied returned both selected files to the live WebView and verified their contents. It also saved and restored the backup. The cause of the isolated hosted multiple-selection failure is unconfirmed.

## Needs from Parseh

The released Add a document page can restore an older draft after the Android picker supplies a Markdown file. The tagged Parseh launcher reproduced this without Android on an upright 800 × 1280 tablet. The delayed restore erased the row and the upload retry failed. In the control run the same file produced one studio document. The upstream handoff records the exact response order, fixture, expected result and Android release check. [Copyable Parseh prompt](markdown-import-upstream.md)

The a0.7.2 proposal in the upstream checkout's `TODOs/PROMPT-a0.7.2.md`, W2 and W3, describes progress and a common busy/idle signal for interactive and headless uses. A signal that includes the direction, partner, active local file transfer and remote job state would replace the shell's version-specific observation. In a0.7.1 an individual heavy-file request lives in an in-memory queue. Its cached partial bytes survive process loss, while repeating that individual request reuses them. A persistent queue upstream would let a one-off fetch restart unattended after process reclamation. Whole-shelf sync already resumes automatically on open. [Released single-file queue](https://github.com/parseh-io/Parseh/blob/a0.7.1/lib/syncheavy.py#L219)

Parseh a0.7.2 delivered both requests: the Markdown page keeps the picked file, and `/__work` with `ParsehApp.busy()`/`idle()` replaced the shell's version-specific observation. Build 3 pins a0.7.2. [Build 3 validation](validation-a0.7.2.md)

Build 2 consumes the a0.7.1 release. All code for pairing, transfers, checkpoints, job execution, drafts and mobile pages comes from that release.

## Build 4: Parseh stays in recent apps

From build 4, Parseh stays alive until the person removes it from recent apps. The owner chose this on 30 November 2026 because the page lost its place while the person was in a chatbot app. While the activity is resumed it sends `EngineService` a keep request (`io.parseh.app.KEEP`). The engine then runs as a foreground service of type `specialUse`. No other type fits an open session that waits for the person. Unlike `dataSync`, `specialUse` has no daily budget, so Android 15's six-hour limit cannot end a kept session. The manifest's `PROPERTY_SPECIAL_USE_FGS_SUBTYPE` says why. The service also binds a no-op `KeepService` in the page's process. That gives the page process and its WebView the same importance as the engine, so Android does not reclaim the page while the person is in another app.

The required card reads "Parseh is ready". It is posted on its own low-importance channel, "Parseh is open", with no sound or vibration, and the person can silence that channel alone. Tapping the card returns to the task as it was. Its **Close Parseh** action ends the keep and removes the task. Swiping Parseh away from recent apps (`onTaskRemoved` for the main task) ends it in the same way. Work already under way keeps the card with its progress until it finishes, under the existing `dataSync` promotion. While kept, the work card replaces the ready card on the same notification ID and the service stays `specialUse`. Back at the root page now sends the task to the background, as Android does since version 12, instead of finishing the activity. The card is re-posted on every resume, so it appears as soon as notifications are allowed.

If Android kills the page's process anyway, the activity returns to the remembered page with no "Starting…" splash while the engine is alive. If the WebView's renderer is lost (`onRenderProcessGone`), the activity rebuilds the WebView and opens the same page. If the same page takes the renderer down again within 30 seconds, it opens the home page instead. Restoring what was on the page is the page's own draft (Parseh a0.7.3, P3.6).

`acceptance.py --only stays-alive` checks all of this on each cell:

- ten minutes in another app: same process, same document, no splash;
- the page's process killed;
- a renderer crash;
- both processes killed;
- Close from the card and a swipe from recent apps.

### Work Parseh left open (Parseh a0.7.5)

From a0.7.5, Parseh saves the work it can resume:
- jobs a computer has taken;
- a film's upload for transcription;
- the queue of recordings and films being fetched;
- a backup's load and reading-help downloads.

When the engine starts, Parseh goes on with this work, and `/__work` lists it with `resumed: true`. The shell keeps its foreground service for it as for any other work. Parseh answers `/__ready` before its recovery has begun, so the shell waits for the first long-poll answer before it treats the engine as idle.

The engine asks `GET /__work/pending` (`{"pending", "needs_unmetered"}`) when it is ready, when work begins and whenever a piece of work ends. It keeps the answer in `no_backup/resume.json`. Two things then start Parseh again:
- **After a restart:** `BootReceiver` schedules a one-off WorkManager job (`ResumeWorker`) when that file says work waits. The job needs any network, or Wi-Fi only when every waiting task needs Wi-Fi. Since Android 15 a boot receiver may not start a data-sync foreground service, so the job may begin a little after the restart. It holds the engine while the resumed work runs, up to nine minutes. What is still left gets another such job.
- **The hourly sync:** it asks the same question when it ends, and schedules that job if work still waits.

The engine also tells Parseh whether the network is metered: `POST /__network` with `{"metered": …}`, at start and on every change of Android's default network. Parseh uses it for its setting "Resume large downloads on mobile data". A Parseh before a0.7.5 has neither door; its 404 counts as nothing pending, and the network report is ignored. [Resume](../app/src/main/java/io/parseh/app/Resume.java)

Checked on Android 16 with a0.7.5: the device restarted while a film was being fetched (2 of 16 MiB). Parseh started 7–8 s after boot without being opened, and the film was whole 76–77 s after boot; Parseh's record of the fetch says `resumed: true` (`--lock-case boot`).

### Removed from recent apps is not a force stop

When Parseh is taken out of recent apps before its engine is ready, Android ends its process with an exit "requested by the user" whose description ends in "remove task". WorkManager takes any such exit for a force stop: at its next start it reschedules every job. It stopped the hourly job that had just started the process, ran the sync with no job holding the process, and Android killed the process within 15–40 s ("excessive binder traffic during cached"), the sync with it.

[ParsehApplication](../app/src/main/java/io/parseh/app/ParsehApplication.java) starts WorkManager itself. Before WorkManager opens, it reads the exits since WorkManager's last force-stop check (`last_force_stop_ms` in `no_backup/androidx.work.workdb`). When every exit requested by the user is a removal from recent apps, it moves that time past them. A real force stop, which does cancel the jobs, is left for WorkManager to see. WorkManager's scheduler inside the process is off too, so work runs only as Android's jobs.

The hourly check opens Parseh and removes it at once before its hourly run, until Android records a "remove task" exit. Without this change the transfer was lost after 30.5 s; with it, the 40 MiB transfer finished after 683 s with the screen off.

### Idle cost, one hour in recent apps

[`tools/acceptance/measure-idle.sh`](../tools/acceptance/measure-idle.sh) installs a release APK signed with a throwaway key on a fresh Pixel 7 emulator (API 36, Google APIs, x86_64). It opens Parseh and waits four minutes for its first start. It then goes Home, turns the screen off, unplugs the virtual battery, resets BatteryStats and samples every five minutes for 60 minutes.

On 30 November 2026 two identical AVDs ran at the same time: one with build 3 (`a0.7.2 (3)`, the tagged release APK) and one with this branch at `c244be5` (same payload).

| | Build 3 | Build 4 (kept) |
|---|---:|---:|
| Engine alive after the hour | no: stopped 30 s after Home | yes, same process |
| Page process alive after the hour | yes, as a cached process | yes, same process |
| Total PSS (page, engine and renderer) at 5 min → 60 min | 148.5 → 130.0 MiB | 262.0 → 259.8 MiB |
| CPU time of both processes over the hour (`/proc`) | 0.10 s (engine gone) | 1.28 s (engine 1.14 s) |
| CPU time of the app's UID, BatteryStats | 0.58 s, including one hourly sync job of 1.6 s wall time | 1.37 s |
| Modeled charge, BatteryStats | 0.0047 mAh | 0.0029 mAh |

Keeping Parseh costs the engine's memory, about 115 MiB more PSS, for as long as the app stays in recent apps. It also costs about one second of CPU an hour, almost all of it the `/__work` long poll that Parseh answers every 20 seconds. The modeled charge is negligible for both builds. Build 3's figure is the higher of the two only because its hourly sync job ran during that hour. These are emulator figures for comparing builds. They do not measure a real phone's drain.
