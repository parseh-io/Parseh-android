# The WebView and Android bridge

The activity starts at the mobile hub after the private Python server answers and Android has installed its HTTP-only launch cookie. It records the relative page path in private preferences. Parseh determines which pages are mobile and keeps its own drafts. Android retains the WebView during rotations and window resizes. After the server process dies, the activity obtains a fresh keyed connection and restores the last page. Android back asks `ParsehPage.onBack()` before using WebView history or leaving the app. Returning from the background calls the page's resume hook.

AndroidX WebKit installs the bridge before the page scripts, for the current loopback scheme, host and port. Native message handling also checks the source origin and main-frame flag. The WebView hands external web links to the browser and external app links to Android's `ACTION_VIEW`. Local file access is disabled. The native download client checks the origin and disables redirects and proxies before attaching the launch key. The WebView hosts the custom fullscreen view used by the video player. [AndroidX origin-scoped messaging and document-start scripts](https://developer.android.com/reference/androidx/webkit/WebViewCompat)

## Light, dark, sepia and the keyboard

The activity has no title bar and uses transparent system bars. It watches the page's theme changes. The kit's resolved chrome colour (`--bg`) reflects an explicit theme. Pages without that variable can supply a matching `theme-color` meta tag. The activity selects dark or light status and navigation icons from the colour's relative luminance. Day and night Android themes expose the system preference to the page. Android force-dark and WebView algorithmic darkening are disabled.

System-bar and display-cutout insets are sent to `ParsehPage.setInsets` in CSS pixels. The WebView itself shrinks above the keyboard. Parseh's device kit measures that resized viewport for its keyboard-aware controls.

## System integrations

- File pickers return WebView-backed `File` objects. Android handles single and multiple selection and opens its camera for image capture. A scoped server binding preserves the document that requested an external picker or QR scan while the person uses it.
- The save bridge stages a page-created Blob in bounded chunks in private storage before opening the save sheet. It removes the temporary copy after saving or cancellation. For a server-produced file, `saveUrl` streams the keyed HTTP response directly into the selected Android document. While the chooser is open, Android's saved activity state carries the Blob's private token or the server's relative path, so the result can be completed if Android reclaims the WebView. The share bridge writes to an app-cache file and grants the chosen recipient read access through a FileProvider.
- QR scanning and page microphone recording request their runtime permission when used. The WebView grants audio capture to the private origin. Android also requires the normal audio-routing permission for WebView recording. Clipboard copy and paste use Android's WebView implementation.
- On a fresh install, the first successful job submission asks for notification permission. Parseh pages dispatch `parseh:job-sent` on `window` (`detail: {id, kind}`) and the bridge listens for it. Tapping a notification opens the job's local path.
- From build 4 (for Parseh a0.7.3), the bridge adds four calls:
  - `ParsehApp.shareFile(name, mime, text, message)` hands a text to Android's share sheet as a file through the FileProvider, with `message` as the receiving app's text. Files of `text/*` types are offered as `text/plain`, which most share targets declare. The file keeps its own name and extension.
  - `ParsehApp.copyText(text)` writes to `ClipboardManager` and reads the text back. It resolves `true` only when the clipboard holds the whole text. Otherwise it rejects with the number of characters kept, or says the clipboard did not take the text.
  - `ParsehApp.pasteText()` resolves to the clipboard's text, or `null` when it holds none.
  - Pages dispatch `parseh:wants-notifications` on `window` or `document` with `detail: {why}` when notifications start to matter, such as the first pairing or the first sync. If notifications are not allowed and the person has not been asked yet, the app shows the page's sentence and then Android's own request. The "asked" flag is shared with `parseh:job-sent`, so the person is asked once.
- From build 4, Parseh is a share target for a chatbot's answer: text, Markdown and JSON, shared as a file, several files or a text (`EXTRA_TEXT`). `AnswerActivity` posts each item, in order and at most 16 MB each, to Parseh's door `POST /__answers/incoming?name=<the file's name>`, with the launch key and the item's type (any other `text/*` goes as `text/plain`). It then opens the `open` path of the last answer Parseh took in Parseh's own window: the page that waits for it, the page that asks which page it is for, or the page that says no page waits and the answer is kept. If Parseh refuses an item, its own words are shown in a toast and nothing opens. If Parseh is not running, the share starts it. The contract is Parseh's `docs/chatbot-round-trip.md`, section 3. [Answers test](../tests/android/answers.py)
- The bridge runs long copies (a backup, an export of gigabytes) on a thread of their own, so a file the page shares or saves meanwhile never waits for them. `copyText` and `pasteText` run at once on the main thread.
- Free space comes from the private volume that holds Parseh. Install identity, app version and background-sync preferences are available to Parseh's existing pages.

## The video door's player (Parseh a0.8.3)

A YouTube video in Parseh's video door plays in a second WebView, `PlayerHost`, laid **underneath** the page's WebView in the same container. Parseh's pages stay on the loopback origin. The player WebView loads Parseh's player page, `youtube/lib/appplayer.html` from the installed tree, with `loadDataWithBaseURL("https://" + getPackageName().toLowerCase(Locale.ROOT) + "/", …)`, so YouTube receives `https://io.parseh.app/` as the Referer. The shell offers the player to the page as `ParsehApp.player` only when the installed Parseh carries that file. An older Parseh embeds YouTube in its page as before. [Player host](../app/src/main/java/io/parseh/app/PlayerHost.java) · [Parseh's contract](https://github.com/parseh-io/Parseh/blob/main/docs/app.md)

- **Settings.** JavaScript and DOM storage on, file and content access off, no mixed content, `setSupportMultipleWindows(false)`, algorithmic darkening off, a black background. The WebView is created when the door calls `open` and destroyed on the door's `close`, on the page's next main-frame navigation, in `disposeWebView` and at the activity's end. It is paused and resumed with the page's WebView, so the app in the background or a locked screen does what it does for the page's own media.
- **The app's host stays in the app.** `shouldInterceptRequest` answers every request for the app's ID with `404` in the app, including the `favicon.ico` the WebView requests by itself, and answers loopback addresses with `403`. A main-frame navigation is cancelled and handed to `openOutside`.
- **One channel.** `WebViewCompat.addWebMessageListener` installs `ParsehPlayerHost` for the origin `https://io.parseh.app` only and accepts messages from the main frame only. YouTube's frame never sees the object. The player WebView has no `AndroidBridge`. Commands are a fixed list (`play`, `pause`, `seek`, `rate`, `mute`, `unmute`, `volume`). The shell checks every number and the 11-character video id and rebuilds each message as JSON data. It never writes a page's value into HTML or script.
- **Placement.** The door reports its box and the rectangles it draws over the box in CSS pixels, together with `devicePixelRatio`, whenever they change. This covers rotation, the keyboard, the side-by-side layout, the divider, the whole-screen layout and scrolling. The shell sizes the WebView with its layout parameters and moves it with its translation.
- **Touch.** The activity's root view chooses a target when a finger goes down. The player receives the whole gesture when the point is inside the box and outside each reported rectangle. Otherwise the page receives it. The player receives the real `MotionEvent`, offset into its own coordinates, so YouTube treats a tap as a user gesture.
- **Playing from a line.** A tap on a transcript line sends `play` as a message, so the player WebView has `setMediaPlaybackRequiresUserGesture(false)`. The shell passes `play` on only after a real touch or key since the player opened. The player page never plays by itself.
- **Full screen.** On a phone the door sets `fs: 0`, so the whole screen is Parseh's layout. With `fs: 1`, YouTube's own ⛶ uses the same custom-view full screen as the page's WebView.

Observed on 10 December 2026 on a Google APIs x86_64 emulator, Android 16 (API 36), Android System WebView `com.google.android.webview 133.0.6943.137`, with Parseh a0.8.3 under development. The embed request for each video carried `referer: https://io.parseh.app/`, and the IFrame API added `origin=https://io.parseh.app`. The WebView's own favicon request and a page `fetch` for the app's host were answered in the app. A tap on the picture started YouTube's player. A tap on a transcript line played from that line. A tap on Parseh's controls over the picture on the whole screen reached Parseh. A `play` sent before any touch was refused. A main-frame navigation went to YouTube's app. YouTube's frames had neither `ParsehPlayerHost` nor `ParsehApp`. [Acceptance check](../tests/android/app_player.py) · [Playback probe](../diagnostics/webview/README.md)

## The app's translator (Parseh a0.8.3)

From build 8, the bridge adds `ParsehApp.translator` with `about()`, `load(model, spec)`, `translate(model, spec, texts)` and `unload()`. Each call answers a Promise, and a failure rejects with an `Error` whose `code` is `memory`, `files` or `runtime`. Calls go over the same `ParsehHost` channel as the rest of the bridge. A reply to a page that has gone is dropped, and a list of sentences is not continued for it. The model runs in the app's `:translator` process, one model at a time, off the main thread. [The app's translator](translator.md) · [Device check](../tests/android/translator_device.py)

## An online dictionary's own page (Parseh a0.8.7)

Some dictionaries have a site that a program cannot read: Dehkhoda answers a program with a browser check. On those sites, Parseh's Dictionary door reads one word at a time from the site's own page, in a view the person sees. From build 12, the bridge adds `ParsehApp.onlineDictionary` on Android 9 and later: `sources()` and `lookUp(source, word)`. The only source is `dehkhoda`. One press opens one page and makes one capture. [Site view](../app/src/main/java/io/parseh/app/SiteActivity.java) · [Its limits](../app/src/main/java/io/parseh/app/SitePolicy.java) · [The capture](../app/src/main/assets/site_capture.js)

- **The address is the app's own.** The app builds `https://dehkhoda.ut.ac.ir/en/dictionary/<word>` from the word, and a page never hands the app an address. A word with `/`, `\`, `?`, `#`, `%` or a control character is refused. So is a word longer than 64 characters.
- **The site's page, as it is.** A full-screen view shows the page under a bar that names the dictionary and the word, with ✕. Back and ✕ close the view, and the page then gets `{state: "closed"}`.
- **The site's check.** A check that passes by itself redirects on the site's own host, and those redirects go through, at most eight loads. If it does not pass by itself, the person passes it by hand. Until a dictionary list is on the page, a tap may move the top page on the site's own host only. It never goes to another dictionary page, another host, or a frame.
- **Nothing else is followed.**
  - Once the word's list is shown, a tap does nothing, and the view moves no more: only the word's own page may finish loading.
  - After 90 seconds with neither the list nor "No results found.", the view gives up. The site's page goes, a plain line stays with ✕, and the press answers `{state: "unreadable"}`.
  - The top page is never another word or another host.
  - A frame may load (a check's own), never on a tap.
  - The view loads nothing from the device's own addresses, private networks, address literals of IPv6, other spellings of an address, or the app's host `io.parseh.app`.
  - It opens no window, downloads nothing, grants no permission, shows no file chooser and has no file access. These are constants in SitePolicy that the view sets.
- **No bridge.** The site's page gets nothing of the app: no `ParsehApp`, no message channel, no injected object. The one script the app runs there is its own capture, `site_capture.js`.
- **One capture, in the shape agreed with Parseh's link extension.** When the word's page shows an entry block (`.word-wrapper`) or the site's "No results found." (`.list-view .empty`), the app takes it once and the view closes. The page gets:
  - `{state: "entry", source, word, url, content: {summary, blocks: [{key, dictionary, headword, pron, source, pos, body}]}}`, where each field is the element's text and `body` is the long text, else the short one, unsplit (the door's reader splits the senses at `||`);
  - or `{state: "absent", source, word, url, content: null}`.
  
  The size limit is the same as the link extension's:
  - whole blocks only, in order, at most 100, while the answer stays under 200,000 characters; nothing is cut inside a block;
  - when blocks were left out, the answer carries `truncated: {kept, of}`, where `of` is the number of entries the page had;
  - only a first block too long by itself answers `{state: "unreadable", content: null}`, as does a capture the app cannot read.
- **Nothing of the site is kept.** The view runs in the app's `:site` process. That process has a WebView data folder of its own (`WebView.setDataDirectorySuffix`), so the site never shares cookies or storage with Parseh's pages. Its cookies, storage and HTTP authentication are wiped when the view opens and when it ends, and its cache when it ends. The capture goes back only to the Parseh page that asked, as the bridge's reply on the device's own server.
- One view is open at a time: a second `lookUp` while one is open rejects. If Android reclaims Parseh's page while the view is open, the answer is dropped, and the person presses again.

**Held on the host.**
- `SitePolicyTest` holds every limit.
- `tests/test_site_view_source.py` holds what lives in the source: no bridge, the one script, nothing sent but the result, the WebView's settings, the process.
- `tests/test_site_capture.py` holds the capture, on stand-in pages in tests/fixtures/site/. They copy the structure of the site's pages and have invented words. No test asks the site.

**On a device.** `tests/android/site_view_device.py` drives the view against a stand-in served from the host. The stand-in exists only in a debug build (`app/src/debug/.../SiteFixture.java`):
- The suite writes the stand-in's origin and a canary token into the app.
- The view loads nothing unless the stand-in answers its canary with that token.
- The suite refuses an APK that is not debuggable, and checks that the canary comes before every word page.
- The release and provisional builds' `SiteFixture` return null. The release check's host part runs `tools/release_fixture_check.py` on the unsigned APK, and sees the same check find the debug APK's stand-in.
- The release check runs the suite as `site-view` in its default set and in every cell (`acceptance.py --only site-view`), held to its ten PASS lines. The suite opens and removes its own two reverse port forwards, 18765 and 18766.

## Lane C checks

On 28 November 2026 a local API 36 emulator with Android System WebView 133.0.6943.137 played YouTube’s IFrame API sample on the upstream HTTP loopback player. Hosted phone and tablet runs on the released a0.7.1 opened the same video in the same WebView version and delivered the tap. The playhead remained at zero, and Parseh displayed YouTube’s embedding-refusal message. On a local tablet the released player advanced on both the IFrame API sample and Blender Studio’s *Spring*. The first *Spring* trial stayed paused at zero with no error message. Both an individual repeat and a two-video repeat played. The diagnostic reports each video separately. [Playback traces and reproduction](../diagnostics/webview/README.md)

The hosted two-video check on 28 November received the embedding refusal for **both** YouTube’s IFrame API sample and Blender Studio’s *Spring*, on both the phone and tablet. Each frame received a real tap and remained at time zero. In the local tablet repeat both playheads advanced after a tap. YouTube’s reason for the environment-dependent result remains unverified. [Hosted two-video run](https://github.com/parseh-io/Parseh-android/actions/runs/46169996535)

A separate Android tablet saved a 105,000-byte Unicode Blob, selected and read two files, saved an Everything backup, and restored a deleted document from the picked backup. Parseh's prompt-copy function wrote to Android's clipboard and the Android paste key placed the text in the field. [YouTube playback evidence and reproduction](../diagnostics/webview/README.md)

A 16 KB page-size emulator opened an ordinary settings backup link through Android's save sheet. After Android reclaimed the WebView with the sheet open, the recreated activity completed the selected ZIP and its manifest validated as `parseh-config/1`. A second process death during a page-created Blob save preserved all 53 UTF-8 bytes. The Android sharesheet delivered a JSON Blob to the separate Example Reader test app with the original filename, MIME type, text and caption. The acceptance runner's `--only export-recovery` repeats both process deaths.

Additional device checks opened Example Reader from a Review later entry, recorded audio with WebView MediaRecorder, opened and cancelled the QR scanner, and returned a JPEG from the emulated camera. Android back exited fullscreen. The status and navigation icons followed all three page themes. The editor viewport shrank for the keyboard and expanded when back dismissed it. Tapping a notification opened its selected page. Killing the engine alone preserved the activity and reopened the same page on a newly authenticated server. [Bridge and backup checks](../tests/android/bridge_acceptance.py) · [Android system integration checks](../tests/android/platform_doors.py)

## Needs from Parseh

A tablet with notification permission denied received a background job’s result. The worker left it unread and the completed drawing was available in Settings → Work sent to a computer. A retained Books page can briefly show the Activity indicator. On the published a0.7.1 pages, a cold Books page opened with a completion over 45 seconds old called the bridge and received `{shown:false}`. It then acknowledged the news without displaying the drawing’s title. Parseh’s foreground news handler should show the result and its link on the restored page when posting a notification fails. This preserves the editor and its draft when that is the page being restored. [Android job checks](../tests/android/workflows.py) · [Published-release reproductions](validation.md#upstream-checks-against-the-published-a071)

Up to a0.7.1, the Markdown add page could lose a selected file when the app returned from the picker; Parseh a0.7.2 fixed it. Android delivered the correct file after resuming the page. On the published a0.7.1 page, a visibility-triggered draft read arriving during upload erased the selected row. The handler in `lib/addflow/doc.html` then failed while reading the missing list. The fix marks the selection as an edit when it assigns the picked files, so Devkit’s revision check discards the stale draft.

The receiver writes each shared file under a unique name and matches the inbox answer by that name. Parseh a0.7.2 keeps each file's result for two minutes and returns those receipts in the inbox request, even when a startup or page read took the file first, so the toast gives the count and the source in that order of events too. If the inbox request fails or a receipt has expired, Android reports “Shared with Review later”.

The QR decoder's optical read of a computer screen and microphone sound quality remain part of the owner's physical-device checks.
