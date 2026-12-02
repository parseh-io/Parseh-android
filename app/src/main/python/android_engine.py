# SPDX-License-Identifier: GPL-3.0-or-later
"""Android storage and process lifetime. All routes, sync and jobs run in upstream Parseh."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import queue
import socket
import sys
import tempfile
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener
import zipfile
import zipimport


def replace_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        part = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            part.unlink(missing_ok=True)
            raise
    os.replace(part, path)


def install(archive, home):
    """Replace only shipped files, with the marker committed last so interrupted installs replay."""
    root = home / "parseh"
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        record, = [n for n in z.namelist() if n.count("/") == 1 and n.endswith("/.parseh-release.json")]
        manifest_bytes = z.read(record)
        manifest = json.loads(manifest_bytes)
        prefix, manifest_name = record.rsplit("/", 1)
        # Use the incoming release's own rules for scaffold files, personal data and retired code.
        loader = zipimport.zipimporter(str(archive) + "/" + prefix + "/lib")
        rules = importlib.util.module_from_spec(loader.find_spec("updater"))
        loader.exec_module(rules)
        installed = root / manifest_name
        previous = json.loads(installed.read_bytes()) if installed.exists() else None
        changes = rules.diff(str(root), previous, manifest)
        recovery = home / "recovered" / manifest["commit"]

        def keep(target, relative):
            copy = recovery / relative
            if not copy.exists():
                copy.parent.mkdir(parents=True, exist_ok=True)
                # Both paths are on the same private volume. The original survives any interruption.
                os.link(target, copy)

        for rel, kind in changes["write"]:
            dest = root / rel
            if kind in ("edited", "foreign"):
                keep(dest, rel)
            data = z.read(prefix + "/" + rel)
            if hashlib.sha256(data).hexdigest() != manifest["files"][rel]["sha256"]:
                raise ValueError("Invalid release file " + rel)
            replace_bytes(dest, data)
            dest.chmod(int(manifest["files"][rel]["mode"], 8))
        for rel, kind in changes["delete"]:
            dest = root / rel
            if kind == "edited":
                keep(dest, rel)
            dest.unlink()
        for rel in changes["modes"]:
            (root / rel).chmod(int(manifest["files"][rel]["mode"], 8))
        replace_bytes(installed, manifest_bytes)


MEASURE = None


def measure(home_path):
    """Debug builds only (EngineService decides): time the start and every request (android_measure.py)."""
    global MEASURE
    import android_measure
    if android_measure.on(home_path):
        android_measure.start(home_path, Path(home_path) / "parseh")
        MEASURE = android_measure


def launch(home_path, device, name, inbox, key):
    home = Path(home_path)
    tree = home / "parseh"
    if MEASURE:
        MEASURE.mark("import-serve")
    # Keep Web Storage on its original origin across cold starts when the port is still available.
    port_file = home / "port"
    try:
        previous_port = int(port_file.read_text())
    except (ValueError, FileNotFoundError):
        previous_port = 0
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", previous_port))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ.update(PARSEH_APP="android", PARSEH_APP_KEY=key, PARSEH_APP_PORT=str(port),
                      PARSEH_APP_DEVICE=device, PARSEH_APP_NAME=name, PARSEH_APP_INBOX=inbox)
    os.chdir(tree)
    sys.path.insert(0, str(tree))
    sys.argv = [str(tree / "serve.py")]
    import serve
    import syncid
    if MEASURE:
        MEASURE.mark("imported-serve")
        MEASURE.instrument(serve, tree)
        if MEASURE.flag("build-process"):
            MEASURE.route_builds()
    # The launcher declares these capabilities before the first pairing or inventory scan.
    # The person's per-kind and per-unit holding choices remain in Parseh's own settings.
    flags = syncid.device()
    if not (flags["send_only"] and flags["holds_little"]):
        syncid.set_device(send_only=True, holds_little=True)
    died = queue.Queue()
    def serve_thread():
        try:
            serve.main()
            died.put("Parseh stopped during startup")
        except BaseException as exc:
            died.put(f"{type(exc).__name__}: {exc}")

    threading.Thread(target=serve_thread, daemon=True, name="parseh-http").start()
    origin = f"http://127.0.0.1:{port}"
    # Parseh answers readiness without reading a shelf.
    http = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 120
    heard = False
    while time.monotonic() < deadline:
        if not died.empty():
            raise RuntimeError(died.get())
        # Only disclose the key once *our* server owns this socket.
        listener = serve.studio.SERVER.get("instance")
        if listener and listener.server_address == ("127.0.0.1", port):
            if MEASURE and not heard:
                heard = True
                MEASURE.mark("listening")
            request = Request(origin + "/__ready", headers={"Cookie": "parseh_app_key=" + key})
            with http.open(request, timeout=10) as response:
                ready = response.status == 200 and json.loads(response.read()).get("ok") is True
            if ready:
                replace_bytes(port_file, str(port).encode("ascii"))
                if MEASURE:
                    MEASURE.ready()
                return origin
        time.sleep(.08)
    raise TimeoutError("Parseh did not answer on this device within two minutes")


def prepare(archive, home_path):
    install(Path(archive), Path(home_path))


def sync_once():
    import syncexchange
    import syncjobs
    syncexchange.sync_now(wait=True)
    syncjobs.step()

