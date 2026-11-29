# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Parseh's bridge through the real Android WebView, clipboard and document provider."""
import json
import re
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET


def ui_tree(target):
    xml = target.adb("shell", "uiautomator dump /data/local/tmp/parseh-saf.xml >/dev/null "
                     "&& cat /data/local/tmp/parseh-saf.xml", check=False)
    return ET.fromstring(xml) if xml.startswith("<?xml") else None


def document_list(tree):
    """Locate the file rows' scroll container in DocumentsUI, including nested layouts."""
    parents = {child: parent for parent in tree.iter() for child in parent}
    pickers = [node for node in tree.iter("node") if node.get("package", "").endswith(".documentsui")]
    def encloses_files(node):
        return (node.get("scrollable") == "true" and
                "Horizontal" not in node.get("class", "") and "chip" not in node.get("resource-id", ""))
    directories = [n for n in pickers if n.get("resource-id", "").endswith("/dir_list")]
    for directory in directories:
        for n in directory.iter("node"):
            if encloses_files(n):
                return n
    # Some DocumentsUI layouts expose scrolling on the parent of the list or its rows.
    rows = [n for n in pickers if n.get("resource-id", "").rsplit("/", 1)[-1] in
            ("item_root", "icon_mime", "icon_mime_sm", "item_date", "item_size")]
    for anchor in directories + rows:
        node = parents.get(anchor)
        while node is not None:
            if encloses_files(node):
                return node
            node = parents.get(node)
    return None


def find_control(target, label, timeout=25):
    end = time.monotonic() + timeout
    labels = []
    previous_rows = None
    earlier = True
    while time.monotonic() < end:
        # Android UIAutomator inspects the native picker as well as the WebView.
        tree = ui_tree(target)
        if tree is None:
            continue
        labels = []
        list_view = None
        tile_center = None
        for node in tree.iter("node"):
            texts = [node.get("text") or "", node.get("content-desc") or ""]
            labels.extend(t for t in texts if t)
            if "." in label and (node.get("package") or "").endswith(".documentsui"):
                if node.get("enabled") == "true" and node.get("content-desc") == "List view":
                    list_view = node
            file_tile = ("." in label and node.get("package", "").endswith(".documentsui") and
                         (node.get("content-desc") or "").startswith(label + ", "))
            if node.get("enabled") == "true" and (file_tile or any(value.casefold() == label.casefold() for value in texts)):
                x1, y1, x2, y2 = map(int, re.findall(r'\d+', node.get("bounds")))
                center = (x1 + x2) // 2, (y1 + y2) // 2
                if not file_tile:
                    return center
                tile_center = center
        if tile_center is not None:
            return tile_center
        # Landscape grid thumbnails expose a separate Preview button while their names can
        # be clipped. List mode exposes the selectable rows even in a short window.
        if list_view is not None:
            x1, y1, x2, y2 = map(int, re.findall(r'\d+', list_view.get("bounds")))
            target.adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
            previous_rows = None
            earlier = True
        elif "." in label and (scroll_area := document_list(tree)) is not None:
            rows = tuple((n.get("text"), n.get("content-desc"), n.get("bounds")) for n in scroll_area.iter("node")
                         if n.get("text") or n.get("content-desc"))
            # The picker can reopen halfway down a remembered directory. An unchanged
            # viewport after a swipe marks an endpoint; search back the other way.
            if rows == previous_rows:
                earlier = not earlier
            previous_rows = rows
            x1, y1, x2, y2 = map(int, re.findall(r'\d+', scroll_area.get("bounds")))
            x = str((x1 + x2) // 2)
            height = y2 - y1
            upper, lower = str(y1 + height // 4), str(y1 + 3 * height // 4)
            start, finish = (upper, lower) if earlier else (lower, upper)
            target.adb("shell", "input", "swipe", x, start, x, finish, "350")
    raise AssertionError(f"Cannot find enabled Android control {label!r} in {labels}")


def tap(target, label, long=False):
    x, y = map(str, find_control(target, label))
    if long:
        target.adb("shell", "input", "swipe", x, y, x, y, "650")
    else:
        target.adb("shell", "input", "tap", x, y)


def choose_backup(target, name):
    from acceptance import APP
    tap(target, name)
    deadline = time.monotonic() + 25
    labels = []
    focus = ""
    confirmed = False
    while time.monotonic() < deadline:
        windows = target.adb("shell", "dumpsys", "window", "displays")
        focus = next((line.strip() for line in windows.splitlines() if "mCurrentFocus=" in line), "")
        if APP + "/" in focus and ".MainActivity" in focus:
            return
        if ".documentsui/" in focus:
            tree = ui_tree(target)
            if tree is not None:
                nodes = [node for node in tree.iter("node")
                         if (node.get("package") or "").endswith(".documentsui")]
                labels = [label for node in nodes for label in (node.get("text"), node.get("content-desc")) if label]
                for node in nodes:
                    action = (node.get("text") or node.get("content-desc") or "").casefold()
                    if not confirmed and action in ("open", "select") and node.get("enabled") == "true":
                        x1, y1, x2, y2 = map(int, re.findall(r'\d+', node.get("bounds")))
                        target.adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
                        confirmed = True
                        break
        time.sleep(.25)
    raise AssertionError(f"Backup picker did not return {name}. Focus={focus}, "
                         f"confirmation tapped={confirmed}, picker controls={labels}")


def launch(page, expression):
    page.js("window.bridgeAnswer = null; (" + expression + ").then(value => window.bridgeAnswer={value}, "
            "error => window.bridgeAnswer={error:String(error)}); true")


def answer(page, description="native bridge response"):
    from acceptance import until
    result = until(description, lambda: page.js("window.bridgeAnswer"), 55)
    assert "error" not in result, result
    return result["value"]

def kill_while_picking(target, pid):
    from acceptance import APP, until
    def stopped():
        if target.pid() != pid:
            return True
        dump = target.adb("shell", "dumpsys", "activity", "activities")
        record = re.search(r"\* Hist  #\d+: ActivityRecord\{[^}]*io\.parseh\.app/\.MainActivity [^}]*\}([\s\S]*?)(?:\* Hist  #|\* Task\{|\Z)", dump)
        return record and "state=STOPPED" in record.group(1) and "mHaveState=true" in record.group(1)
    until("stopped Activity with registered document picker state", stopped, 45)
    if target.pid() == pid:
        target.adb("shell", "run-as", APP, "kill", "-9", pid)
    until("original WebView process went away", lambda: target.pid() != pid)


def exports(target, page, stack, tmp, reclaim=False):
    from acceptance import SENDER, until
    from platform_doors import top_activity
    token = "export-" + uuid.uuid4().hex[:7]
    page.goto("/m/settings/")
    pid = target.pid()
    # An ordinary link to an attachment, without the download attribute used by upstream's JS bridge.
    page.js("""const a=document.createElement('a'); a.href='/settings/api/backups/settings';
               document.body.append(a); a.click(); a.remove(); true""")
    find_control(target, "Save")
    tree = ET.fromstring(target.adb("shell", "cat", "/data/local/tmp/parseh-saf.xml"))
    editor = next(row for row in tree.iter("node") if row.get("class") == "android.widget.EditText")
    name = editor.get("text")
    assert re.fullmatch(r"parseh-settings-backup-\d{8}-\d{4}\.zip", name), name
    assert name not in target.adb("shell", "ls", "-1", "/sdcard/Download").splitlines(), name
    stack.callback(target.adb, "shell", "rm", "-f", "/sdcard/Download/" + name, check=False)
    if reclaim:
        kill_while_picking(target, pid)
    tap(target, "Save")
    def saved():
        target.adb("pull", "/sdcard/Download/" + name, str(tmp / name), check=False)
        return (tmp / name).exists() and zipfile.is_zipfile(tmp / name)
    until("ordinary link saved through DocumentsUI", saved, 90)
    with zipfile.ZipFile(tmp / name) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("parseh-config.json"))["format"] == "parseh-config/1"
    print("PASS: ordinary attachment link reached Android's save sheet and produced a valid settings backup", flush=True)
    page = target.page(stack)

    if reclaim:
        name = token + "-staged.txt"
        content = "Saved after Android reclaimed the WebView. پارسه"
        pid = target.pid()
        launch(page, "ParsehApp.save(" + json.dumps(name) + ",'text/plain',new Blob([" + json.dumps(content) + "]))")
        find_control(target, "Save")
        kill_while_picking(target, pid)
        tap(target, "Save")
        def blob_saved():
            target.adb("pull", "/sdcard/Download/" + name, str(tmp / name), check=False)
            return (tmp / name).exists() and (tmp / name).read_bytes() == content.encode()
        until("staged page Blob saved after process death", blob_saved, 90)
        page = target.page(stack)
        print("PASS: both the server download and the page Blob survived process death inside the save sheet", flush=True)

    name = token + ".json"
    content = json.dumps({"text": "پارسه " + token}, ensure_ascii=False)
    caption = "Caption " + token
    launch(page, "ParsehApp.share(" + json.dumps(name) + ",'application/json',new Blob([" +
           json.dumps(content) + "])," + json.dumps(caption) + ")")
    assert answer(page)["shared"]
    if page.js("innerWidth > innerHeight && innerHeight < 600"):
        # On a short landscape phone, expand the share sheet before tapping its bottom row.
        find_control(target, "Sharing 1 file")
        tree = ET.fromstring(target.adb("shell", "cat", "/data/local/tmp/parseh-saf.xml"))
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", tree.find("node").get("bounds")))
        x = str((x1 + x2) // 2)
        target.adb("shell", "input", "swipe", x, str(y1 + (y2-y1)*3//4), x, str(y1 + (y2-y1)//4), "350")
    tap(target, "Example Reader")
    def received():
        raw = target.adb("shell", "run-as", SENDER, "cat", "files/shared-observation.json", check=False)
        try:
            result = json.loads(raw)
        except ValueError:
            return False
        return result if result.get("name") == name else False
    result = until("recipient read its granted content URI", received)
    assert result == {"action": "android.intent.action.SEND", "authority": "io.parseh.app.files",
                      "mime": "application/json", "caption": caption, "name": name, "content": content}, result
    target.adb("shell", "input", "keyevent", "BACK")
    until("return from sharing", lambda: top_activity(target, ".MainActivity"))
    print("PASS: Android sharesheet delivered the named Unicode Blob and caption to another app", flush=True)
    return target.page(stack)


def run(target, page, stack, tmp):
    from acceptance import document, until
    assert page.js("typeof ParsehApp.deviceId() === 'string' && !!ParsehApp.deviceId() && "
                   "ParsehApp.version().includes('(') && document.cookie.indexOf('parseh_app_key') === -1")
    assert page.js("ParsehApp.freeSpace()") > 0
    assert page.js("ParsehApp.network()") in ("wifi", "metered", "none")
    assert page.js("ParsehApp.setBackgroundSync('wrong-mode').then(()=>false,()=>true)")
    token = "parseh-" + uuid.uuid4().hex[:6]
    first, second = token + "-a.txt", token + "-b.txt"
    # First do a chunked byte save, then select that actual Android document from the page.
    content = "persian بین " * 7000
    launch(page, "ParsehApp.save(" + json.dumps(first) + ", 'text/plain', new Blob(['persian بین '.repeat(7000)]))")
    tap(target, "Save")
    assert answer(page)["saved"]
    remote = "/sdcard/Download/"
    on_disk = tmp / first
    target.adb("pull", remote + first, str(on_disk))
    assert on_disk.read_text() == content
    on_disk = tmp / second
    on_disk.write_text("second file")
    target.adb("push", str(on_disk), remote + second)
    # Publish the pushed test file to Android's Downloads collection.
    target.adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
               "-d", "file:///sdcard/Download/" + second)

    launch(page, "ParsehApp.pickFile('text/plain', true).then(async files => "
                 "Promise.all(files.map(async f => ({name:f.name, size:f.size, "
                 "text:(await f.slice(0,16).text()).slice(0,6)}))))")
    # Open Downloads explicitly when the system picker starts in Recent.
    tap(target, first, long=True)
    tap(target, second)
    tap(target, "Select")
    got = {f["name"]: f for f in answer(page)}
    assert got[first]["size"] == len(content.encode()) and got[first]["text"] == "persia", got
    assert got[second]["text"] == "second", got
    print("PASS: large Unicode Blob saved and two native File objects picked and read", flush=True)

    # A streamed Parseh backup travels from the local server straight to the selected Android URI.
    backup = token + "-backup.zip"
    doc_id = document(page.api, "Restored tablet document " + token)
    launch(page, "ParsehApp.saveUrl('/settings/api/backups/everything'," + json.dumps(backup) + ")")
    tap(target, "Save")
    assert answer(page)["saved"]
    target.adb("pull", remote + backup, str(tmp / backup))
    with zipfile.ZipFile(tmp / backup) as z:
        assert z.testzip() is None and len(z.namelist()) > 0
    doc_url = "/studio/api/docs/" + doc_id
    assert page.api(doc_url, method="DELETE")["ok"]
    launch(page, "ParsehApp.pickFile('application/zip', false).then(files => {"
                 "window.pickedBackup = files[0]; return files.map(f => ({name:f.name, size:f.size})); })")
    choose_backup(target, backup)
    picked = answer(page, "bridge to return the selected backup File")
    assert picked == [{"name": backup, "size": (tmp / backup).stat().st_size}], picked
    launch(page, "fetch('/m/settings/api/backup-look?name=' + encodeURIComponent(window.pickedBackup.name),"
                 "{method:'POST', body:window.pickedBackup}).then(r => r.json())")
    looked = answer(page, "Parseh to inspect the selected backup ZIP")
    assert looked["ok"] and looked["token"], looked
    applied = page.api("/m/settings/api/backup-load", {"token": looked["token"], "replace": False})
    assert applied["ok"], applied
    task_url = "/m/settings/api/task?id=" + applied["task"]
    def restored():
        status = page.api(task_url)
        if status["state"] == "error":
            raise AssertionError(status)
        return status["state"] == "done"
    until("backup restored", restored, 90)
    assert token in json.dumps(page.api(doc_url)), "restored document is missing"
    print("PASS: keyed backup saved to Android, picked and restored the removed document", flush=True)

    # Write via the WebView clipboard API, then paste via Android's hardware paste key.
    page.goto("/m/docs/add/")
    # Android's clipboard requires a focused view. Put a real touch into the WebView after the SAF handoff.
    x, y = page.js("window.clipboardField = document.createElement('textarea'); "
                   "clipboardField.style.cssText='position:fixed;z-index:2147483647;left:8px;top:130px;width:180px';"
                   "document.body.append(clipboardField); "
                   "const rect=clipboardField.getBoundingClientRect();"
                   "[Math.round((rect.x+20)*devicePixelRatio),Math.round((rect.y+10)*devicePixelRatio)]")
    target.adb("shell", "input", "tap", str(x), str(y))
    until("focused WebView", lambda: page.js("document.hasFocus() && document.activeElement===clipboardField"))
    assert page.js("AddFlow.copyText(" + json.dumps(token) + ")"), "Parseh prompt copy failed"
    page.js("clipboardField.focus()")
    target.adb("shell", "input", "keyevent", "KEYCODE_PASTE")
    until("Android clipboard paste", lambda: page.js("clipboardField.value") == token)
    page.js("clipboardField.remove()")
    print("PASS: WebView copy and Android paste", flush=True)
    return exports(target, page, stack, tmp)
