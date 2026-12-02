# SPDX-License-Identifier: GPL-3.0-or-later
"""Debug builds only: where the engine's time goes on this device. EngineService turns it on when
<home>/measure/on exists (only `adb shell run-as`, so only a debuggable build, can make that file).

Writes into <home>/measure/:
  boot.jsonl      the startup phases, and samples of every busy thread until 20 s after the first answer
  requests.jsonl  each request: path, status, time to the first byte, total time, threads, open connections
  gil.jsonl       once a second, how late a 50 ms sleep woke up (how long others held the interpreter)
  dumps/          every thread's stack while a request was in flight for 1 s, 3 s and 10 s
Nothing here changes what Parseh answers."""
import itertools
import json
import os
from pathlib import Path
import sys
import threading
import time

OUT = None
_lock = threading.Lock()
_files = {}
_inflight = {}            # request id -> record
_connections = [0]
_seq = itertools.count(1)
_dumps = itertools.count(1)
_ready_at = [None]
# Requests that wait for a change on purpose.
LONG_POLLS = ("/__work?after=",)


def on(home):
    return (Path(home) / "measure" / "on").is_file()


def now():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def write(name, record):
    with _lock:
        out = _files.get(name)
        if out is None:
            out = _files[name] = open(OUT / name, "a", buffering=1)
        out.write(json.dumps(record) + "\n")


def mark(what, **extra):
    """A startup phase, on the same clock as Android's SystemClock.elapsedRealtime()."""
    write("boot.jsonl", dict(extra, mark=what, t=now()))
    try:
        from java import jclass
        jclass("android.util.Log").i("ParsehTiming", "%s %.3f" % (what, now()))
    except Exception:
        pass


def native_threads():
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("Threads:"):
                return int(line.split()[1])
    except OSError:
        pass
    return None


def frames(frame, tree):
    """The stack, outermost first, with paths shortened to the Parseh tree or the standard library."""
    rows = []
    while frame is not None:
        code = frame.f_code
        path = code.co_filename
        if path.startswith(tree):
            path = path[len(tree):].lstrip("/")
        else:
            path = "/".join(path.split("/")[-2:])
        rows.append("%s:%s:%d" % (path, code.co_name, frame.f_lineno))
        frame = frame.f_back
    return rows[::-1]


IDLE = ("wait", "select", "poll", "sleep", "accept", "recv_into", "readinto", "_wait_for_tstate_lock",
        "get", "readline", "recv", "_recv_into", "epoll")


def busy(stack):
    leaf = stack[-1].split(":")[1] if stack else ""
    return leaf not in IDLE


def names():
    return {t.ident: t.name for t in threading.enumerate()}


def dump(reason, tree):
    n = next(_dumps)
    if n > 400:
        return
    current = sys._current_frames()
    labels = names()
    lines = ["%s at %.3f, %d Python threads, %d native threads, %d open connections" % (
        reason, now(), len(current), native_threads() or -1, _connections[0])]
    with _lock:
        flying = [dict(r) for r in _inflight.values()]
    for r in flying:
        lines.append("  in flight %.2f s: %s %s on thread %s" % (now() - r["start"], r["method"], r["path"],
                                                                labels.get(r["thread"], r["thread"])))
    for ident, frame in current.items():
        lines.append("")
        lines.append("Thread %s (%s)%s" % (labels.get(ident, "?"), ident,
                                          "" if busy(frames(frame, tree)) else " idle"))
        lines.extend("    " + row for row in frames(frame, tree))
    (OUT / "dumps").mkdir(exist_ok=True)
    (OUT / "dumps" / ("%d-%03d.txt" % (os.getpid(), n))).write_text("\n".join(lines) + "\n")


def watch(tree):
    """Dump every thread while a request is slow; sample busy threads during startup."""
    boot_until = None
    while True:
        time.sleep(.05)
        t = now()
        if _ready_at[0] is not None and boot_until is None:
            boot_until = _ready_at[0] + 20
        if boot_until is None or t < boot_until:
            labels = names()
            me = threading.get_ident()
            for ident, frame in sys._current_frames().items():
                if ident == me or labels.get(ident, "").startswith("measure-"):
                    continue
                stack = frames(frame, tree)
                if busy(stack):
                    write("samples.jsonl", {"t": t, "thread": labels.get(ident, str(ident)), "stack": stack})
        with _lock:
            slow = [r for r in _inflight.values() if not r["path"].startswith(LONG_POLLS)]
        for r in slow:
            age = t - r["start"]
            for step in (1, 3, 10):
                if age >= step and step not in r["dumped"]:
                    r["dumped"].append(step)
                    dump("%s %s in flight for %.2f s" % (r["method"], r["path"], age), tree)


def interpreter_lag():
    """A 50 ms sleep that wakes late means another thread held the interpreter (or the CPU was busy)."""
    worst, second = 0.0, int(now())
    while True:
        start = now()
        time.sleep(.05)
        late = now() - start - .05
        worst = max(worst, late)
        if int(now()) != second:
            write("gil.jsonl", {"t": second, "worst_ms": round(worst * 1000, 1)})
            worst, second = 0.0, int(now())


def instrument(serve, tree):
    """Wrap Parseh's request handler from outside: Parseh's own files are not changed."""
    handler = serve.Handler
    original_parse, original_end, original_one = handler.parse_request, handler.end_headers, handler.handle_one_request
    original_setup, original_finish = handler.setup, handler.finish

    def setup(self):
        with _lock:
            _connections[0] += 1
        return original_setup(self)

    def finish(self):
        with _lock:
            _connections[0] -= 1
        return original_finish(self)

    def parse_request(self):
        ok = original_parse(self)
        if ok:
            record = {"id": next(_seq), "start": now(), "method": self.command, "path": self.path,
                      "thread": threading.get_ident(), "dumped": [], "connections": _connections[0],
                      "py_threads": threading.active_count(), "native_threads": native_threads()}
            self._measure = record
            with _lock:
                _inflight[record["id"]] = record
        return ok

    def end_headers(self):
        original_end(self)
        record = getattr(self, "_measure", None)
        if record is not None and "first_byte" not in record:
            record["first_byte"] = now()

    def handle_one_request(self):
        self._measure = None
        try:
            return original_one(self)
        finally:
            record = self._measure
            if record is not None:
                end = now()
                with _lock:
                    _inflight.pop(record["id"], None)
                write("requests.jsonl", {
                    "start": round(record["start"], 4), "method": record["method"], "path": record["path"],
                    "status": getattr(self, "_status", 0),
                    "ttfb_ms": round((record.get("first_byte", end) - record["start"]) * 1000, 1),
                    "total_ms": round((end - record["start"]) * 1000, 1),
                    "connections": record["connections"], "py_threads": record["py_threads"],
                    "native_threads": record["native_threads"], "dumps": record["dumped"]})

    handler.setup, handler.finish = setup, finish
    handler.parse_request, handler.end_headers, handler.handle_one_request = parse_request, end_headers, handle_one_request


def start(home, tree):
    global OUT
    OUT = Path(home) / "measure"
    process_start = None
    try:
        ticks = int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19])
        process_start = ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        pass
    mark("python-measure-start", process_start=process_start)
    threading.Thread(target=watch, args=(str(tree),), name="measure-watch", daemon=True).start()
    threading.Thread(target=interpreter_lag, name="measure-lag", daemon=True).start()


def ready():
    _ready_at[0] = now()
    mark("engine-answered")


def flag(name):
    """A switch the test sets with `run-as`, next to <home>/measure/on."""
    return bool(OUT) and (OUT / name).is_file()


def route_builds():
    """Before Parseh a0.7.5 calls io.parseh.app.BuildProcess itself: send its tools (inproc.run_python) to the
    ":build" process from outside, as a0.7.5 will, so the shell's side is measured on today's Parseh."""
    import inproc
    import subprocess
    from java import jclass
    build = jclass("io.parseh.app.BuildProcess")
    original = inproc.run_python

    def run_python(script, args=(), cwd=None, timeout=None, **kw):
        script = os.path.abspath(os.path.join(cwd or os.getcwd(), script))
        argv = [str(a) for a in args]
        start = now()
        answer = json.loads(build.run(script, json.dumps(argv), cwd or "", int((timeout or 0) * 1000)))
        write("builds.jsonl", {"script": os.path.basename(script), "args": argv[:3], "returncode": answer["returncode"],
                               "ms": round((now() - start) * 1000)})
        return subprocess.CompletedProcess([sys.executable, script] + argv, answer["returncode"],
                                           answer["stdout"], answer["stderr"])
    run_python.original = original
    inproc.run_python = run_python
    mark("builds-routed")
