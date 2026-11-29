#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Feed the built shell observations from the pinned job sender, including an interrupted offer."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zipfile


def check(apk):
    root = Path(__file__).resolve().parents[2]
    classes, = (root / "app/build/intermediates/javac/debug").rglob("io/parseh/app/EngineWork$JobProgress.class")
    classpath = classes.parents[3]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with zipfile.ZipFile(apk) as package, package.open("assets/parseh.zip") as payload, zipfile.ZipFile(payload) as z:
            module, = [n for n in z.namelist() if n.endswith("/lib/syncjobs.py")]
            lib = Path(module).parent
            for name in z.namelist():
                if Path(name).parent == lib and name.endswith(".py"):
                    z.extract(name, folder)
        sys.path.insert(0, str(folder / lib))
        import syncjobs

        contents = b"real job input" * 150
        source = folder / "recording"
        source.write_bytes(contents)
        rec = {"id": "0123456789abcdef", "kind": "transcribe", "args": {}, "state": "waiting",
               "stage": "sending", "asked_of": "other", "inputs": {
                   "voice": {"sha": "test", "size": len(contents), "path": str(source)}}}
        received = bytearray()
        samples = []

        def partner(pid, op, payload, body):
            assert pid == "other" and op == "jobs.put" and payload["offset"] == len(received)
            # The endpoint uses _public for exactly the fields the shell reads.
            public = syncjobs._public(rec)
            samples.append(json.dumps(public["sending"]))
            received.extend(body)
            return {"ok": True, "have": len(received), "done": len(received) == len(contents)}, None

        with patch.object(syncjobs, "CHUNK", 512), patch.object(syncjobs, "_names", return_value={"other": "Desk"}), \
                patch.object(syncjobs, "_call", side_effect=partner):
            syncjobs._put_inputs(rec, "other", [{"inner": "voice"}])
        assert received == contents and samples[1] != samples[2]

        # This nested, platform-independent class is the one javac built for the APK.
        # Run it on the host JVM; the Android process is unnecessary for monotonic time and byte counts.
        java = folder / "Check.java"
        java.write_text('''class Check {
    public static void main(String[] chunk) throws ReflectiveOperationException {
        Class<?> type = Class.forName("io.parseh.app.EngineWork$JobProgress");
        var sample = type.getDeclaredConstructor(type, String.class, String.class, long.class);
        var active = type.getDeclaredMethod("transferring", long.class);
        sample.setAccessible(true);
        active.setAccessible(true);
        Object stale = sample.newInstance(null, "sending", chunk[0], 0L);
        Object unchanged = sample.newInstance(stale, "sending", chunk[0], 3000L);
        if ((boolean) active.invoke(unchanged, 3000L)) throw new AssertionError("stale offer held foreground");
        Object moving = sample.newInstance(unchanged, "sending", chunk[1], 6000L);
        if (!(boolean) active.invoke(moving, 6000L)) throw new AssertionError("missed real upload");
        Object cut = sample.newInstance(moving, "sending", chunk[1], 22000L);
        if ((boolean) active.invoke(cut, 22000L)) throw new AssertionError("cut upload still held foreground");
    }
}
''')
        subprocess.run(["java", "-cp", str(classpath), str(java), samples[1], samples[2]], check=True)
    print("PASS: active job upload protected, stale offer and interrupted byte count idle")


if __name__ == "__main__":
    check(sys.argv[1])
