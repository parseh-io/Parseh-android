# SPDX-License-Identifier: GPL-3.0-or-later
"""Two real installs, one calls-only. Check the a0.8.0 decisions in Android System WebView."""
import http.client
import json
from pathlib import Path
import runpy
import sys
import time


def paced_partner():
    """Like paced_computer.py, delay a real reply on the disposable computer only.

    Stop after it has read its shelf. A second Sync now must then be a second
    step, not coalesced before the first step or begun as a separate session.
    """
    tree = Path.cwd()
    sys.path[:0] = [str(tree), str(tree / "lib")]
    import syncexchange

    have = syncexchange.OPS["sync.have"]
    gate = tree.parent / "hold-shelf"
    log = tree.parent / "shelf-sessions"

    def record(partner, payload, body):
        response = have(partner, payload, body)
        with log.open("a") as stream:
            print(payload.get("session", ""), file=stream)
        deadline = time.monotonic() + 15
        while gate.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        return response

    syncexchange.OPS["sync.have"] = record
    runpy.run_path(str(tree / "serve.py"), run_name="__main__")


def run(target, page, stack, apk, root):
    from acceptance import APP, document, pair_partner, start_partner, until

    target.adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    port, computer = start_partner(stack, apk, root, launcher=Path(__file__).resolve())
    peer = pair_partner(target, page, stack, port, computer)
    devices = "/settings/api/devices/"
    docs = "/studio/api/docs/"

    def overview():
        return page.api(devices + "overview", {})

    def idle():
        status = overview()["status"]["partners"].get(peer, {})
        return status.get("state") == "idle" and status.get("last_ok") and not status.get("last_error")

    def sync():
        page.api(devices + "sync-now", {"partner": peer})

    until("initial pairing sync complete", idle, 90)
    page.goto("/m/settings/devices/")
    until("paired computer on Your computers", lambda: page.js(
        f"""!!document.querySelector('#as-devices [data-partners]:not([inert]) [data-partner="{peer}"] [data-sync]')"""))
    # “Paired devices” heads the computer list. The app calls its section “Your computers”.
    assert page.js("document.body.innerText.includes('Your computers')")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", "/settings/devices/")
        response = connection.getresponse()
        assert response.status == 200 and b'<h2>Paired devices</h2>' in response.read(), response.status
    finally:
        connection.close()
    print("PASS: Paired devices on the computer and its live card in Your computers", flush=True)

    gate, log = root / "hold-shelf", root / "shelf-sessions"
    first = document(computer, "The saved edit")
    before = len(log.read_text().splitlines())
    gate.touch()
    try:
        sync()
        until("first shelf snapshot", lambda: len(log.read_text().splitlines()) > before, 10)
        second = document(computer, "The two edits")
        sync()
    finally:
        gate.unlink()
    until("two pulls completed", idle, 90)
    sessions = log.read_text().splitlines()[before:]
    assert len(sessions) >= 2 and sessions[0] and len(set(sessions)) == 1, sessions
    line = page.api("/__work")["last"][peer]
    assert line.startswith("2 received · 0 sent · 0 waiting · 0 failed"), line
    print("PASS: one sync session, two steps with one document each:", line, flush=True)

    def read(api, doc):
        return api(docs + doc)["markdown"]

    def edit(api, doc, phrase):
        original = read(api, doc)
        assert "One." in original, original
        changed = original.replace("One.", phrase)
        api(docs + doc, {"markdown": changed}, method="PUT")
        return changed

    for doc in (first, second):
        assert read(page.api, doc) == read(computer, doc)
    page.goto("/studio/")
    # The same entry point as the studio and upstream's device check (devices_page.mjs).
    page.js(f"void ParsehSync.askDelete({{kind:'doc',id:{json.dumps(first)}}}, {{title:'The saved edit'}})")
    until("Cancel focused", lambda: page.js("document.activeElement.matches('[data-sync-delete] [data-box=cancel]')"))
    labels = page.js("[...document.querySelectorAll('[data-sync-delete] [data-box]')].map(b => b.innerText)")
    # Since Parseh a0.8.1 a device's box has no "Remove from this device only": it points to Where it is →
    # Leave on <computer> instead (Parseh docs/sync.md, "Choosing what a device holds", decision 13).
    assert labels == ["Delete on every device", "Cancel"], labels
    said = page.js("document.querySelector('[data-sync-delete]').innerText")
    assert "To make room without deleting, use Where it is \u2192 Leave on " in said, said
    page.js("document.querySelector('[data-sync-delete] [data-box=cancel]').click()")
    assert read(page.api, first) == read(computer, first)
    print("PASS: delete box with Delete on every device and Cancel, Cancel initially focused, Leave on the computer "
          "pointed to, and no change on cancel", flush=True)

    # Deleting the device copy after the edit also checks that a later deletion cannot win.
    saved = edit(computer, first, "Saved before deletion.")
    page.api(docs + first, method="DELETE")
    assert first not in {d["id"] for d in page.api(docs.rstrip("/"))["docs"]}
    sync()
    until("edit restored after deletion", lambda: any(e["what"] == "back" and e["deleted_here"]
                                                     for e in overview()["settled"]), 90)
    until("edit and deletion sync complete", idle)
    assert read(page.api, first) == read(computer, first) == saved
    print("PASS: an edit beats deletion on both shelves", flush=True)

    page.goto("/studio/doc/" + second)
    unit = page.js("document.body.dataset.syncUnit")
    assert unit and unit.startswith("doc:"), unit
    local = edit(page.api, second, "The device wrote this.")
    # other-version refreshes this unit in the device change log. Make the computer edit strictly later.
    assert not page.api(devices + "other-version", {"unit": unit})["others"]
    after_local = page.js("Date.now()") / 1000
    until("computer clock past the device edit", lambda: time.time() > after_local)
    newest = edit(computer, second, "The computer wrote this.")
    page.goto("/studio/doc/" + second + "/edit")
    until("editor offers the difference", lambda: page.js(
        "document.querySelector('[data-sync-other] [data-box=look]')?.innerText === 'Look at the difference'"))
    page.js("document.querySelector('[data-sync-other] [data-box=look]').click()")
    diff = until("lines that would change", lambda: page.js("document.querySelector('[data-box-diff]')?.textContent"))
    assert "-The device wrote this." in diff and "+The computer wrote this." in diff, diff
    assert read(page.api, second) == local
    page.js("document.querySelector('[data-sync-other] [data-box=keep]').click()")
    until("editor lease", lambda: page.api(devices + "unit", {"unit": unit})["editing"])
    page.goto("/")
    until("editor released its lease", lambda: not page.api(devices + "unit", {"unit": unit})["editing"])
    sync()
    until("newer version won", lambda: any(e["what"] == "newer" and e["unit"] == unit and not e["here_won"]
                                           for e in overview()["settled"]), 90)
    until("newest version sync complete", idle)
    assert "questions" not in overview()
    assert read(page.api, second) == read(computer, second) == newest
    print("PASS: Look at the difference preserved both edits, then newest won without questions", flush=True)

    page.goto("/m/settings/devices/")
    until("Settled by sync", lambda: page.js(
        "document.querySelector('[data-settled-card] h3')?.innerText.includes('Settled by sync')"))
    assert page.js("document.querySelector('[data-settled-what=back]')?.innerText.includes('came back')")
    button = "[data-settled-what=newer] [data-settled-put-back]"
    assert page.js(f"document.querySelector('{button}')?.innerText") == "Put this device’s back"
    page.js(f"document.querySelector('{button}').click()")
    until("restored local text", lambda: read(page.api, second) == local)
    print("PASS: Settled by sync showed both decisions and Put this device’s back restored the text", flush=True)


if __name__ == "__main__":
    paced_partner()
