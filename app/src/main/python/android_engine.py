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
from urllib.error import HTTPError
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


def launch(home_path, device, name, inbox, key):
    home = Path(home_path)
    tree = home / "parseh"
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
    # a0.7.2 answers readiness without reading a shelf. A release without the door builds the hub instead.
    door = "/__ready"
    http = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if not died.empty():
            raise RuntimeError(died.get())
        # Only disclose the key once *our* server owns this socket.
        listener = serve.studio.SERVER.get("instance")
        if listener and listener.server_address == ("127.0.0.1", port):
            request = Request(origin + door, headers={"Cookie": "parseh_app_key=" + key})
            try:
                with http.open(request, timeout=10) as response:
                    ready = response.status == 200 and (door == "/" or json.loads(response.read()).get("ok") is True)
            except HTTPError as error:
                if error.code != 404 or door == "/":
                    raise
                door = "/"
                continue
            if ready:
                replace_bytes(port_file, str(port).encode("ascii"))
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


def watch_work(changed):
    """Subscribe to released completion hooks and locate the two filesystem event sources."""
    import syncexchange
    import syncheavy
    import syncjobs
    def inspect(*unused):
        changed.run()
    for callbacks in (syncexchange.BEFORE_PULL, syncexchange.AFTER_PULL, syncexchange.AFTER_PUSH, syncheavy.ON_END):
        callbacks.append(inspect)
    return [syncjobs._path(), syncheavy._home()]  # _home creates the cache even before the first fetch.


def active_transfer():
    """a0.7.1 exposes pulls/fetches in status(), but marks the partner idle during push.

    Observe the released per-partner mutex, shared by all three paths. Reading it
    never acquires a transfer lock or enumerates the shelf. The scheduler worker
    covers the handover from pull to push. Only the shell's adapter knows this
    version-specific detail.
    """
    import syncexchange as exchange
    with exchange._LOCK:
        home = exchange._home()
        partner = next((pid for (root, pid), lock in exchange._PLOCKS.items()
                        if root == home and lock.locked()), None)
        if partner is None:
            partner = next((pid for pid, worker in exchange._SCHED["workers"].copy().items()
                            if worker.is_alive()), None)
    if partner:
        return exchange._name(partner)
    # An individual omitted file uses its own transfer queue, outside exchange's unit locks.
    import syncheavy
    for job in syncheavy.fetching():
        if job["state"] == "fetching":
            if job.get("partner"):
                return exchange._name(job["partner"])
            # a0.7.1 records the actual source after the last chunk. If there are
            # several possible computers, do not guess which one is supplying it.
            sources = syncheavy._partner_order(job["unit"])
            return exchange._name(sources[0]) if len(sources) == 1 else "a computer"
    return ""


def result_bytes(job):
    """Observe only the partial outputs of this install's accepted job during collection."""
    import syncjobs
    if len(job) != 16 or any(ch not in "0123456789abcdef" for ch in job):
        return 0
    total = 0
    for folder, _, files in os.walk(syncjobs._files_dir(job)):
        for name in files:
            if name.endswith(".part"):
                try:
                    total += os.path.getsize(os.path.join(folder, name))
                except FileNotFoundError:
                    pass  # The collector just renamed the complete output.
    return total
