# SPDX-License-Identifier: GPL-3.0-or-later
"""A pack assembled on the computer carries its machine readings (Parseh a0.8.3): the app shows one on the press,
with its credit and caution, with no translator in the app and none asked.

The computer is unpacked from the APK's own payload, so lib/wordmachine.py is the candidate's. Its pack is
words_device's fixture pack (with the oven sentences nobody translated), and the readings are written by that
lib/wordmachine.py as the computer's step writes them. The device gets the pack through the real sync and Get.

    tests/android/acceptance.py --serial emulator-5560 --app app-debug.apk --sender sender-debug.apk \\
        --fixture-checkout ../Parseh --only words-readings
"""
import subprocess
import sys

from acceptance import APP, pair_partner, start_partner, until
from words_device import PAIR, QUERY, click, one_bar, only_new, visible

LINE = "THE COMPUTER'S READING OF THE OVEN SENTENCE"


def pack_with_readings(checkout, tree):
    subprocess.run([sys.executable, "-B", "-c", """
import sys, os, json
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
import words_fixture as F, app_device, wordgen, wordmachine
path = sys.argv[3]
os.makedirs(os.path.dirname(path), exist_ok=True)
c = F.italian(path + '.new', extra=F.solo_words())
c.execute("INSERT OR REPLACE INTO meta VALUES ('bands', ?)", (json.dumps(app_device.BANDS['under']),))
c.commit()
srcs = wordmachine.sentences(c)
c.close()
assert srcs, 'the fixture pack has no sentence nobody translated'
os.replace(path + '.new', path)
credit = {"provider": "check", "name": "The device check's translator", "licence": "CC0", "licence_note": "",
          "reliability": "THE CHECK'S CAUTION.", "model": "0", "from": "it", "to": "en",
          "made": "2026-12-12", "made_on": "the check's computer", "count": len(srcs), "of": len(srcs), "empty": 0}
wordmachine._write(path, [(wordgen.sentence_hash(s), sys.argv[4]) for s in srcs], credit, {})
print(len(srcs), 'readings written')
""", str(checkout / "tests"), str(tree / "lib"), str(tree / "corpus/it-en.words.db"), LINE], check=True)


def run(target, page, stack, apk, tmp, checkout):
    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    # No translation model is put in the app (words_device.install_model is not called).
    assert not target.adb("shell", "run-as", APP, "ls", "no_backup/parseh/mt", check=False).strip(), \
        "the app holds a translation model"
    port, computer = start_partner(stack, apk, tmp, lambda tree: pack_with_readings(checkout, tree))
    peer = pair_partner(target, page, stack, port, computer)
    page.api("/settings/api/devices/sync-now", {"partner": peer})
    until("the computer's pack offered", lambda: page.api("/words/api/state" + QUERY)["offers"], 120)
    page.goto(PAIR)
    click(page, "[data-wd-get]")
    visible(page, '[data-pack-state="current"]', 300)
    page.goto(PAIR)
    page.js("document.querySelector('[data-wd-machine-card]').open = true")
    assert page.js("document.querySelector('[data-wd-pack-machine]').dataset.wdPackMachine") == "here"
    card = visible(page, "[data-wd-pack-machine]")
    assert "no translator needed on this device" in card, card
    assert not page.js("!!document.querySelector('[data-wd-machine-make]')"), "the device offers to make readings"
    print("Pair page's card:", card, flush=True)
    page.api("/words/api/settings", {"code": "it", "gloss": "en", "changes": {"direction": "production"}})
    only_new(target)
    page.goto(PAIR + "study?topic=noun.artifact", PAIR + "study")
    one_bar(page, "Study")
    ex = page.js("ParsehWords.study.current()")
    assert ex["unit"] == "forno" and ex["machine"]["stored"] == LINE, ex
    click(page, "[data-wd-machine-go]")
    assert visible(page, "[data-wd-machine-line] bdi", 10) == LINE          # at once: nothing to load or ask
    by = visible(page, "[data-wd-machine-by]")
    assert "The device check's translator" in by, by
    assert visible(page, "[data-wd-machine-line] [data-wd-machine-warn]") == "THE CHECK'S CAUTION."
    click(page, "#btn-origin")
    credit = visible(page, "[data-wd-machine-credit]")
    assert "when the pack was assembled, and kept in the pack" in credit and "the check's computer" in credit, credit
    print("The press:", by, "| the sheet:", credit, flush=True)
    assert not page.js("performance.getEntriesByType('resource').some(e => /\\/mt\\/api\\/translate/.test(e.name))")
    assert not target.adb("shell", "pidof", APP + ":translator", check=False), "the app's translator was started"
    print("PASS: the pack's machine reading on the press, credited, with no translator in the app", flush=True)
