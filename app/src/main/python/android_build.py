# SPDX-License-Identifier: GPL-3.0-or-later
"""The ":build" process: Parseh's long tools (a reader's build and the like) run here, in a second Python, so the
engine's server keeps its interpreter for the pages. Parseh calls it through io.parseh.app.BuildProcess.run
(Parseh's lib/inproc.py, a0.7.5); the tool runs as Parseh's own inproc.run_main would run it in the engine."""
import io
import json
import os
from pathlib import Path
import runpy
import sys
import traceback

_TREE = [None]


def _ready(home):
    if _TREE[0]:
        return
    tree = Path(home) / "parseh"
    os.environ.setdefault("PARSEH_APP", "android")
    for folder in (tree / "lib", tree):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    os.chdir(tree)
    _TREE[0] = tree


def _own(script, args, cwd):
    """The same run as inproc.run_main, for a Parseh without it."""
    script = os.path.abspath(os.path.join(cwd or os.getcwd(), script))
    out, err = io.StringIO(), io.StringIO()
    saved = sys.argv, list(sys.path), os.getcwd(), sys.stdout, sys.stderr
    code = 0
    try:
        sys.argv = [script] + list(args)
        sys.path.insert(0, os.path.dirname(script))
        if cwd:
            os.chdir(cwd)
        sys.stdout, sys.stderr = out, err
        try:
            runpy.run_path(script, run_name="__main__")
        except SystemExit as e:
            if e.code is None:
                code = 0
            elif isinstance(e.code, int):
                code = e.code
            else:
                err.write(str(e.code) + "\n")
                code = 1
        except Exception:                                # noqa: BLE001 -- the run fails, not the process
            traceback.print_exc(file=err)
            code = 1
    finally:
        sys.argv, sys.path[:] = saved[0], saved[1]
        try:
            os.chdir(saved[2])
        except OSError:
            pass
        sys.stdout, sys.stderr = saved[3], saved[4]
    return code, out.getvalue(), err.getvalue()


def run(home, script, argv_json, cwd):
    _ready(home)
    args = [str(a) for a in json.loads(argv_json or "[]")]
    try:
        import inproc
        done = inproc.run_main(script, args, cwd or None)
        code, out, err = done.returncode, done.stdout, done.stderr
    except ImportError:
        code, out, err = _own(script, args, cwd or None)
    return json.dumps({"returncode": int(code), "stdout": out or "", "stderr": err or ""})
