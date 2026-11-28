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
- On a fresh install, the foreground bridge checks Parseh's sent-job list while the page is visible and notification permission is still needed. The first sent job triggers the permission prompt. Tapping a notification opens the job's local path.
- Free space comes from the private volume that holds Parseh. Install identity, app version and background-sync preferences are available to Parseh's existing pages.

## Lane C checks

On 28 November 2026 a local API 36 emulator with Android System WebView 133.0.6943.137 played YouTube’s IFrame API sample on the upstream HTTP loopback player. Hosted phone and tablet runs on the released a0.7.1 opened the same video in the same WebView version and delivered the tap. The playhead remained at zero, and Parseh displayed YouTube’s embedding-refusal message. The diagnostic now measures each video separately, including Blender Studio’s *Spring* as a second sample. [Playback traces and reproduction](../diagnostics/webview/README.md)

A separate Android tablet saved a 105,000-byte Unicode Blob, selected and read two files, saved an Everything backup, and restored a deleted document from the picked backup. Parseh's prompt-copy function wrote to Android's clipboard and the Android paste key placed the text in the field. [YouTube playback evidence and reproduction](../diagnostics/webview/README.md)

A 16 KB page-size emulator opened an ordinary settings backup link through Android's save sheet. After Android reclaimed the WebView with the sheet open, the recreated activity completed the selected ZIP and its manifest validated as `parseh-config/1`. A second process death during a page-created Blob save preserved all 53 UTF-8 bytes. The Android sharesheet delivered a JSON Blob to the separate Example Reader test app with the original filename, MIME type, text and caption. The acceptance runner's `--only export-recovery` repeats both process deaths.

Additional device checks opened Example Reader from a Review later entry, recorded audio with WebView MediaRecorder, opened and cancelled the QR scanner, and returned a JPEG from the emulated camera. Android back exited fullscreen. The status and navigation icons followed all three page themes. The editor viewport shrank for the keyboard and expanded when back dismissed it. Tapping a notification opened its selected page. Killing the engine alone preserved the activity and reopened the same page on a newly authenticated server. [Bridge and backup checks](../tests/android/bridge_acceptance.py) · [Android system integration checks](../tests/android/platform_doors.py)

## Needs from Parseh

A tablet with notification permission denied received a background job’s result. The worker left it unread and the completed drawing was available in Settings → Work sent to a computer. A retained Books page can briefly show the Activity indicator. On the published a0.7.1 pages, a cold Books page opened with a completion over 45 seconds old called the bridge and received `{shown:false}`. It then acknowledged the news without displaying the drawing’s title. Parseh’s foreground news handler should show the result and its link on the restored page when posting a notification fails. This preserves the editor and its draft when that is the page being restored. [Android job checks](../tests/android/workflows.py) · [Published-release reproductions](validation.md#upstream-checks-against-the-published-a071)

The Markdown add page can lose a selected file when the app returns from the picker. Android delivered the correct file after resuming the page. On the published a0.7.1 page, a visibility-triggered draft read arriving during upload erased the selected row. The handler in `lib/addflow/doc.html` then failed while reading the missing list. Parseh should mark the selection as an edit when it assigns the picked files, so Devkit’s existing revision check can discard the stale draft.

The published inbox returns an added or duplicate count and a source for each file it consumes in the receiver’s request. If opening Review later consumes a file first, the subsequent receiver request returns an empty list. The item is available in Review later and Android reports “Shared with Review later”. A successful receipt keyed by the filename would let the receiver report the count and source in that order of events too.

The first-job permission prompt uses the existing job-list endpoint. An upstream event on successful submission could remove the foreground polling. The QR decoder's optical read of a computer screen and microphone sound quality remain part of the owner's physical-device checks.
