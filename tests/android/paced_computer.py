# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the APK's own computer, pacing and recording successful real blob reads and writes."""
import json
from pathlib import Path
import runpy
import sys
import time


if __name__ == "__main__":
    tree = Path.cwd()
    sys.path[:0] = [str(tree), str(tree / "lib")]
    import syncexchange

    def measured(original, uploading):
        def record(partner, payload, body):
            response, data = original(partner, payload, body)
            chunk = body if uploading else data
            if not (chunk and response.get("ok")):
                return response, data
            pacing = json.loads((tree.parent / "pace.json").read_text())
            if payload["sha"] in pacing:
                # A killed receiver may request the last in-flight reply again.
                name = "uploads.jsonl" if uploading else "chunks.jsonl"
                with (tree.parent / name).open("a") as log:
                    print(json.dumps([time.monotonic(), payload["sha"], payload["offset"], len(chunk)]), file=log)
                time.sleep(pacing[payload["sha"]])
            return response, data
        return record

    for op in ("sync.blob", "sync.put"):
        syncexchange.OPS[op] = measured(syncexchange.OPS[op], op == "sync.put")
    runpy.run_path(str(tree / "serve.py"), run_name="__main__")
