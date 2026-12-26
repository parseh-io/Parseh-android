# The owner's phone check

About 20 minutes on your own phone, once per release: after the signed draft is on the phone ([Releasing, Sign and publish, step 4](releasing.md#sign-and-publish-the-apk)) and before you publish it. The release check on the computer has already run the app's code on an emulator. What it cannot show is this: an ARM phone, its real gesture bar, keyboard, camera, microphone, WebView and battery rules, and the update over the build you really have.

**How to do it.** Keep this page open on the computer. Do the steps in order on the phone. Each step says what to do and what you should see. Tick it when you see that. When you see something else, write down what you saw, take a screenshot if you can, and go on with the next step; stop only if the app will not open. At the end, copy the result block into the validation page.

**Before you start** (1 minute). Have at hand:
- the phone, with the published Parseh on it, the one people have now: do **not** uninstall it;
- a book on its shelf, a studio document, and some words in Words (whatever you already use);
- a paired computer, switched on, on the same Wi-Fi;
- the draft's `parseh-android.apk`, downloaded on the phone from the draft release.

Note **Settings → About** in Parseh now: that is the build you update from.

## The steps

**1. The update** (2 min)
- [ ] Open the downloaded `parseh-android.apk` and confirm **Update**.
- You should see: Android says the app was updated (never "App not installed"). In Parseh, **Settings → About** shows the new `aX.Y.Z (N)`.

**2. What you had is still there** (1 min)
- [ ] Open **Books**, the **Studio**, and **Words**.
- You should see: your books, your documents (with any unsaved changes offered back), and your Words progress, as before the update.

**3. A cold start** (0.5 min)
- [ ] Swipe Parseh away from recent apps, then open it from the launcher.
- You should see: its first page within about 3 seconds, never a blank or white page.

**4. A word's cloud in a book stays open** (1 min)
- [ ] Open a book's reader. Tap one word in the text with your finger and lift it.
- You should see: the word's cloud (its gloss) opens **and stays open** while you read it, for as long as you like, not closing by itself a moment later. A tap on another word moves the cloud; a tap on the page outside it closes it.

**5. The Dictionary door** (1 min)
- [ ] From the hub, open the **Dictionary**. Look up a word of a language you read.
- You should see: the door opens on the phone page, the word's entry is shown with its source named. Press Android's **back**: you return to where you opened it, on the same page and place.

**6. The Texts shelf** (1 min)
- [ ] From the hub, open **Texts**. Open a text (or paste a short one), and tap a chunk of it.
- You should see: the text opens, the chunk's sheet opens. Android's **back** closes the sheet first and leaves you on the text; a second **back** goes back to the Texts shelf.

**7. Sheets above the gesture bar, and the keyboard** (2 min)
- [ ] In **Words → Your words**, open the filters sheet, then a word's forget sheet; press Android's **back** in each.
- [ ] In Your words' search, type a word with the phone's own keyboard, in Persian or Arabic letters.
- You should see: each sheet's last button wholly above the gesture bar; **back** closes the sheet and the page stays. The search finds the word; the field and the first rows stay above the keyboard.

**8. A translation made on the phone** (1 min, only if a translator model is installed)
- [ ] In a reader, on a line, choose a translation made on this device.
- You should see: a line appears in about a second; the app does not close.

**9. A video** (1.5 min)
- [ ] Open a video. Touch the picture to play; touch a line to play from it; then **⛶** and Android's **back**.
- You should see: it plays only after the touch, from that line; **back** leaves full screen on the same page.

**10. A share from another app** (1 min)
- [ ] From the browser or Files, share a text or a file to Parseh.
- You should see: it lands where it waits (Review later, or the page that waits for it), and the other app stays usable.

**11. The microphone and the camera** (1 min)
- [ ] In an add page, record a few seconds of sound; then take or pick a photo with the real camera.
- You should see: the recording plays back; the photo is taken in.

**12. A sync while the phone is locked** (2 min)
- [ ] With the paired computer on, tap **Sync now**, lock the phone for a minute, unlock it, and touch the sync notification.
- You should see: the sync finished while the phone was locked; the notification opens **Your computers**.

**13. Out of reach and back** (1 min)
- [ ] On a page that needs the computer, turn Wi-Fi off, wait a few seconds, then turn it on again.
- You should see: Parseh says the computer is out of reach and does not hang; with Wi-Fi back it carries on.

**14. A backup** (0.5 min)
- [ ] **Settings → Backups**: save a backup outside the app.
- You should see: the file is where you chose, with today's date.

**15. A word in Dehkhoda, on the site itself** (3 min; from build 12)
This is the first time Parseh asks Dehkhoda's own site from a phone: nothing before this step has ever asked it. Do it once, with one Persian word you know, such as ساختن.
- [ ] In the **Dictionary**, look up the Persian word, then press **Look up in Dehkhoda**.
- You should see: a page of Dehkhoda's own opens inside Parseh, under a bar that says "Dehkhoda · <the word>" with **✕**. When the word's entry is there, the page closes by itself and the entry shows in Parseh, with Dehkhoda named.
- If the site shows a check ("Checking your browser…", "Please complete the security check", a box to tick or a puzzle): wait 10 seconds. If it stays, do what it asks with your finger, as in a browser. You have 90 seconds from your last touch, and 5 minutes in all.
- If nothing comes, the page gives way to the line "The dictionary's entry did not appear. Close this with ✕ and press again." Press **✕**. Parseh then says it could not read the answer and gives you the link to the word on Dehkhoda's site. "Could not be read" means only that: the site did not show the entry to the view in time, or showed something Parseh cannot read. Nothing is wrong with your dictionaries, and nothing was saved.
- [ ] Then press **Look up in Dehkhoda** on a second word, then on a word the site lacks (a made-up one).
- You should see: no check this time if you passed one at the first word. For the made-up word, Parseh says Dehkhoda has no entry for it.
- Write down, whatever happens: did a check appear at the first word? Did it pass by itself, by your touch, or not at all, and roughly how long did it take? Did it come back at the second word? Did the entry show in Parseh? If it never passed, take a screenshot of the check before you press ✕.

**Total: about 19 minutes.**

## Where it is recorded

In `docs/validation-<version>.md`, a section `## The owner's phone check`. Paste this block and fill it in: `ok`, or what you saw instead; `not done` and why for a step you could not do.

```
Phone: <model>, Android <version>, Android System WebView <version> (Settings → Apps)
Updated from: <the version Settings → About showed before step 1>
 1 the update:                         ok
 2 what you had is still there:        ok
 3 a cold start:                       ok
 4 a word's cloud in a book stays open: ok
 5 the Dictionary door:                ok
 6 the Texts shelf:                    ok
 7 sheets and the keyboard:            ok
 8 a translation on the phone:         ok | not done (no translator model installed)
 9 a video:                            ok
10 a share from another app:           ok
11 the microphone and the camera:      ok
12 a sync while locked:                ok
13 out of reach and back:              ok
14 a backup:                           ok
15 a word in Dehkhoda:                 ok | what was seen: check yes/no; passed by itself / by touch / not at all, in about N s;
                                       at the second word yes/no; entry shown yes/no; the made-up word: no entry
```

The release is not published with a step that is not `ok` unless the validation page says why that is acceptable.
