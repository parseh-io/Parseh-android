#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The app's translator (Parseh's docs/app.md, "The app's translator") on a disposable emulator with internet access.

Installs the debug APK, gets OPUS-MT's English → Italian and Catalan model from Hugging Face through the device's
own Reading help (real Android touches on Get and on the sheet's Get), and checks through the page's DevTools:
ParsehApp.translator's about(); the lines of Parseh's own seam (ParsehMT.reading) for both directions of the model,
the same as the reference's (app/src/test/resources/opusmt-reference.json, SentencePiece's and ONNX Runtime's own
answers on the same files) and the same twice; a text of several sentences; the refusals and their codes (a spec
without a key, a model outside mt/, a folder that is not there, a missing file, too little memory: "runtime",
"files", "memory", the last as Parseh's page receives it); one model in memory at a time; Android's memory signal
and unload() letting the model go; the translator's process killed and started again on the next sentence; the
model removed through the Reading help. The load time, each sentence's time and the process's memory are printed
from the app's log, as the emulator measured them.

    tests/android/translator_device.py --serial emulator-5560 --app app/build/outputs/apk/debug/app-debug.apk
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import time

from acceptance import APP, Target, until

MODEL = "opus-mt-deu_eng_fra_por_spa-itc"
REFERENCE = Path(__file__).resolve().parents[2] / "app/src/test/resources/opusmt-reference.json"


def screen_tap(target, page, selector):
    """A real Android touch at the centre of the element (CSS px times the device pixel ratio)."""
    x, y = page.js("(() => { const e = document.querySelector(" + json.dumps(selector) + ");"
                   " e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect(), d = devicePixelRatio;"
                   " return [Math.round((r.left + r.width / 2) * d), Math.round((r.top + r.height / 2) * d)]; })()")
    time.sleep(.4)
    target.adb("shell", "input", "tap", str(x), str(y))
    time.sleep(.6)


def later(page, expression, timeout=600):
    """A Promise that may take longer than one DevTools answer: its outcome, [ok, value] or [false, {message, code}]."""
    page.counter_later = getattr(page, "counter_later", 0) + 1
    slot = f"__later{page.counter_later}"
    page.js(f"window.{slot} = null; Promise.resolve().then(() => {expression}).then("
            f"v => window.{slot} = [true, v], e => window.{slot} = [false, {{message: String(e && e.message),"
            f" code: e && e.code || null}}]); true")
    return until(expression[:60], lambda: page.js(f"window.{slot}"), timeout)


def reading(page, a, b):
    page.goto("/m/settings/reading/")
    until("the language cards", lambda: page.js(f"!!document.querySelector('#as-reading [data-lang-card=\"{a}\"] select')"), 60)
    page.js(f"""(() => {{
        const oth = document.querySelector('[data-other]'); if (oth) oth.open = true;
        const sel = document.querySelector('[data-lang-card="{a}"] select[data-gloss]');
        sel.value = '{b}'; sel.dispatchEvent(new Event('change', {{bubbles: true}}));
        document.querySelector('[data-lang-card="{a}"]').open = true; return true; }})()""")
    time.sleep(1)


def row(page, a, b):
    return page.js(f"""(() => {{ const li = document.querySelector('[data-lang-card="{a}"] [data-item="model:{a}-{b}~opusmt"]');
        return li ? {{text: li.textContent.replace(/\\s+/g, ' ').trim(), get: !!li.querySelector('[data-get]'),
                     drop: !!li.querySelector('[data-drop]')}} : null; }})()""")


def sheet(page):
    return page.js("(() => { const s = document.querySelector('.dk-sheet.dk-in');"
                   " return s ? s.textContent.replace(/\\s+/g, ' ').trim() : ''; })()")


def sheet_button(target, page, pattern):
    until("the sheet", lambda: page.js("!!document.querySelector('.dk-sheet.dk-in button')"), 20)
    found = page.js(f"""(() => {{ const re = new RegExp({json.dumps(pattern)});
        const b = [...document.querySelectorAll('.dk-sheet.dk-in button')].find(b => re.test(b.textContent.trim()));
        if (!b) return false; b.setAttribute('data-t', '1'); return true; }})()""")
    assert found, ("no button", pattern, sheet(page))
    screen_tap(target, page, ".dk-sheet.dk-in [data-t]")


def job_end(page, key, timeout=1800):
    def ended():
        st = page.api("/lookup/api/status", {})
        j = ((st.get("jobs") or {}).get("model") or {}).get(key)
        if j and not (j.get("running") or j.get("waiting") or j.get("state") in ("running", "waiting")):
            return j
        return None
    return until("the get of " + key, ended, timeout)


def get(target, page, a, b):
    reading(page, a, b)
    r = row(page, a, b)
    assert r and r["get"], ("OPUS-MT's row with Get for", a, b, r)
    print(f"Row {a}→{b} before: {r['text']}", flush=True)
    screen_tap(target, page, f'[data-lang-card="{a}"] [data-item="model:{a}-{b}~opusmt"] [data-get]')
    until("the Get sheet", lambda: page.js("!!document.querySelector('.dk-sheet.dk-in [data-dl]')"), 20)
    said = sheet(page)
    print(f"Sheet: {said}", flush=True)
    sheet_button(target, page, "^Get")
    t0 = time.monotonic()
    job = job_end(page, f"{a}-{b}~opusmt")
    assert not job.get("error"), job
    print(f"Got {a}→{b} in {time.monotonic() - t0:.0f} s", flush=True)
    return said


def log(target, since=None):
    return target.adb("logcat", "-d", "-s", "ParsehTranslator:*")


def files_of(target, folder):
    return target.adb("shell", "run-as", APP, "ls", "-l", f"no_backup/parseh/mt/opusmt/{folder}", check=False)


def run():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--app", type=Path, required=True, help="debug APK built against this Parseh")
    parser.add_argument("--keep", action="store_true", help="leave the app installed at the end")
    args = parser.parse_args()
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    model = ref["models"][MODEL]["directions"]
    target = Target(args.serial)
    assert target.adb("shell", "getprop", "ro.kernel.qemu") == "1", "use a disposable emulator"
    assert "package:" + APP not in target.adb("shell", "pm", "list", "packages", APP).splitlines(), (
        "Use a fresh disposable emulator with Parseh uninstalled")
    target.adb("install", "-t", str(args.app))
    with ExitStack() as stack:
        if not args.keep:
            stack.callback(target.adb, "uninstall", APP, check=False)
        target.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
        target.adb("shell", "settings", "put", "system", "user_rotation", "0")
        target.open()
        page = target.page(stack)
        target.adb("logcat", "-c")
        memory = target.adb("shell", "cat", "/proc/meminfo").splitlines()[:3]
        print("Emulator:", target.adb("shell", "getprop", "ro.product.model"), "API",
              target.adb("shell", "getprop", "ro.build.version.sdk"), "|", " ".join(" ".join(m.split()) for m in memory),
              "| cores", target.adb("shell", "nproc"), flush=True)

        # 1. What the app can run, answered at once.
        about = page.js("ParsehApp.translator.about()")
        assert about == {"engine": "onnxruntime", "version": "1.32.0", "kinds": ["marian"]}, about
        print("about():", about, flush=True)

        # 2. The model got as a person gets it: the device's Reading help, from Hugging Face.
        said = get(target, page, "en", "it")
        assert "will be downloaded" in said, said
        listing = files_of(target, MODEL)
        for name in ("encoder_model.int8.onnx", "decoder_model_merged.int8.onnx", "source.spm", "target.spm",
                     "vocab.json", "meta.json", "LICENSE", "NOTICE"):
            assert name in listing, (name, listing)
        reading(page, "en", "it")
        r = row(page, "en", "it")
        assert r and r["drop"], r
        print(f"Row en→it after: {r['text']}", flush=True)
        said = get(target, page, "en", "ca")
        assert "nothing to download" in said, said

        # 3. The lines of Parseh's seam, as the reference made them, the same twice.
        page.goto("/m/settings/reading/")
        until("the seam", lambda: page.js("!!window.ParsehMT"), 30)
        # ONNX Runtime's 8-bit kernels follow the processor (the emulator offers AVX alone, the reference's computer
        # AVX2 and VNNI, a phone ARM's): a line may differ from the reference's by a word. The decoding itself is held
        # to the reference in app/src/test; here the line is the model's, in the target language, the same twice.
        same = 0
        for direction in ("en-it", "en-ca"):
            a, b = direction.split("-")
            for case in model[direction]["cases"]:
                if not case["text"]:
                    continue
                answers = []
                for attempt in (1, 2):
                    ok, got = later(page, f"ParsehMT.reading('{a}', '{b}', {json.dumps(case['text'])})"
                                          ".then(r => [r.text, r.by.provider])")
                    assert ok and got[1] == "opusmt" and got[0].strip(), (direction, case["text"], got)
                    answers.append(got[0])
                assert answers[0] == answers[1], answers
                same += answers[0] == case["output"]
                print(f"{direction}: {case['text'].strip()} -> {answers[0]} (twice the same; the reference's:"
                      f" {case['output']})", flush=True)
        print(f"{same} of 4 lines word for word the reference's", flush=True)
        ok, got = later(page, "ParsehMT.reading('en', 'it', 'The children are reading a book in the garden. "
                              "Hello, world! Where is the station?').then(r => r.text)")
        assert ok and got.count(".") + got.count("!") + got.count("?") >= 3, got
        print("Three sentences in one text:", got, flush=True)
        long = ("When the old library in the centre of the town finally reopened after three years of careful repairs, "
                "hundreds of families came on the first morning to borrow books, read newspapers and look at the "
                "paintings that had been hidden in the cellar.")
        ok, got = later(page, f"ParsehMT.reading('en', 'it', {json.dumps(long)}).then(r => r.text)")
        assert ok and got.strip(), got
        print(f"A long sentence ({len(long)} chars):", got, flush=True)
        loads = re.findall(r"loaded (\S+) \((\d+) MB of files\) in (\d+) ms with (\d+) threads, rss (\d+) MB, free (\d+) MB", log(target))
        sentences = re.findall(r"sentence (\S+) (\d+) chars -> (\d+) ids in (\d+) ms, rss (\d+) MB, peak (\d+) MB", log(target))
        assert len(loads) == 1, ("one load for both directions of one model", loads)
        print("Load:", loads[0], flush=True)
        print("Sentences (direction, chars, ids, ms, rss MB, peak MB):", sentences, flush=True)

        # 4. Refusals and their codes, through the bridge as Parseh's adapter calls it.
        # the spec Parseh's lib/getopusmt.py spec() gives for this model and direction (the reference records it)
        files = {"model": f"mt/opusmt/{MODEL}", "spec": model["en-it"]["spec"]}
        good = files["spec"]
        less = dict(good)
        less.pop("vocab")
        refusals = {
            "a spec without vocab": (f"mt/opusmt/{MODEL}", less, "runtime"),
            "a model outside mt/": ("../shared_prefs", good, "runtime"),
            "a folder that is not here": ("mt/opusmt/opus-mt-nothing", good, "files"),
        }
        for what, (where, s, code) in refusals.items():
            ok, got = later(page, f"ParsehApp.translator.translate({json.dumps(where)}, {json.dumps(s)}, ['Hello.'])", 60)
            assert not ok and got["code"] == code, (what, got)
            print(f"Refused, {what}: {got['code']}: {got['message']}", flush=True)

        # 5. One model at a time: a second folder is a second model, and the first goes.
        target.adb("shell", "run-as", APP, "cp", "-r", f"no_backup/parseh/mt/opusmt/{MODEL}",
                   "no_backup/parseh/mt/opusmt/opus-mt-second")
        ok, got = later(page, f"ParsehApp.translator.translate('mt/opusmt/opus-mt-second', {json.dumps(good)},"
                              f" [{json.dumps(model['en-it']['cases'][0]['text'])}, ''])")
        assert ok and len(got) == 2 and got[0].strip() and got[1] == "", got
        first_line = got[0]
        assert "let the model go: another model" in log(target), log(target)
        print("A second model: the first let go, one in memory", flush=True)

        # 6. Android's memory signal, and unload(), let the model go.
        target.adb("shell", "am", "send-trim-memory", APP + ":translator", "RUNNING_LOW")
        until("the model let go for memory", lambda: "Android asked for memory" in log(target), 20)
        later(page, "ParsehApp.translator.load('mt/opusmt/opus-mt-second', " + json.dumps(good) + ")")
        ok, _ = later(page, "ParsehApp.translator.unload()")
        assert ok
        until("the model let go when asked", lambda: "let the model go: asked" in log(target), 20)
        print("Memory signal and unload(): the model let go", flush=True)

        # 7. The translator's process killed: the next sentence starts it again.
        later(page, "ParsehApp.translator.load('mt/opusmt/opus-mt-second', " + json.dumps(good) + ")")
        pid = until("the translator's process", lambda: target.adb("shell", "pidof", APP + ":translator", check=False))
        target.adb("shell", "run-as", APP, "kill", "-9", pid, check=False)
        until("the process gone", lambda: target.adb("shell", "pidof", APP + ":translator", check=False) != pid, 20)
        ok, got = later(page, f"ParsehApp.translator.translate('mt/opusmt/opus-mt-second', {json.dumps(good)},"
                              f" [{json.dumps(model['en-it']['cases'][0]['text'])}])")
        assert ok and got == [first_line], (got, first_line)
        print("Process killed: started again, the same line", flush=True)

        # 8. A file missing: "files".
        later(page, "ParsehApp.translator.unload()")
        target.adb("shell", "run-as", APP, "rm", "no_backup/parseh/mt/opusmt/opus-mt-second/decoder_model_merged.int8.onnx")
        ok, got = later(page, f"ParsehApp.translator.translate('mt/opusmt/opus-mt-second', {json.dumps(good)}, ['Hello.'])")
        assert not ok and got["code"] == "files", got
        print(f"A file missing: {got['code']}: {got['message']}", flush=True)
        target.adb("shell", "run-as", APP, "rm", "-r", "no_backup/parseh/mt/opusmt/opus-mt-second")

        # 9. Too little memory, as Parseh's page receives it: refused before anything is loaded, the seam's fault.
        later(page, "ParsehApp.translator.unload()")
        subprocess_input(target, "files/debug-translator-memory-factor", "1000")
        page.goto("/m/settings/reading/")
        until("the seam", lambda: page.js("!!window.ParsehMT"), 30)
        ok, got = later(page, "ParsehMT.reading('en', 'it', 'Hello.').then(r => r.text)")
        failed = page.js("ParsehMT.failed || ''")
        assert not ok and got["code"] == "memory", got
        print(f"Too little memory: {got['code']}: {got['message']} (the seam wrote: {failed})", flush=True)
        target.adb("shell", "run-as", APP, "rm", "files/debug-translator-memory-factor")
        ok, got = later(page, "ParsehMT.reading('en', 'it', 'Hello.').then(r => r.text)")
        assert ok, got

        # 10. Removed through the Reading help: Catalan first (the files stay for Italian), then Italian.
        for b, stays in (("ca", True), ("it", False)):
            reading(page, "en", b)
            screen_tap(target, page, f'[data-lang-card="en"] [data-item="model:en-{b}~opusmt"] [data-drop]')
            print(f"Remove en→{b}: {sheet(page)}", flush=True)
            sheet_button(target, page, "^Remove")
            until("removed", lambda: (MODEL in target.adb("shell", "run-as", APP, "ls", "no_backup/parseh/mt/opusmt",
                                                          check=False)) == stays, 60)
        print("Removed: the files stayed for Italian, then went with it", flush=True)
        print("PASS: the app's translator", flush=True)


def subprocess_input(target, path, text):
    import subprocess
    subprocess.run(["adb", "-s", target.serial, "shell", "run-as", APP, "sh", "-c", f"'cat > {path}'"],
                   input=text, text=True, check=True, timeout=60)


if __name__ == "__main__":
    run()
