#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand between the adb server and the emulator's adb port, so that the emulator does not drop the connection.

Emulator 37.3.10 carries adb over its own bridge (virtio-vsock), which now and then closes the connection when the
device sends one message longer than 64 KB: a big dumpsys, or the device log streamed in a burst. adb then says
"connection terminated: read failed", and every later command of the check fails. Traced on 31 December 2026: the
emulator closed the socket itself, twice, each time after such a message (2 of 364; none of 23 058 shorter ones).

adb lets each side say, in its first message, how long a message it takes. This relay lowers the computer's number to
32 KB and passes every other byte on as it is. Nothing is asked again, waited for or hidden: a connection that ends
on either side ends on the other.

    tools/adb_relay.py 5554
    ANDROID_ADB_SERVER_PORT=5756 emulator -ports 5554,5755 ...

The emulator is emulator-5554 as ever: adb reaches it at 5555, where the relay listens, and the emulator's own adb port
is 5755. The emulator tells the adb server of itself, and gives a few adb commands of its own while it boots; both go
through 5756, which is the adb server with 5755 and 5754 read as 5555 and 5554.
"""
import os
import socket
import struct
import sys
import threading

LARGEST = 32768
BEHIND = 200   # the emulator's own ports are this much above those adb knows it by
HEADER = 24   # command, arg0, arg1 (in CNXN: the longest message this side takes), length, checksum of the data, magic


def limited(header, largest=LARGEST):
    """The computer's CNXN header with its longest message lowered; any other header as it is."""
    command, version, longest = struct.unpack("<4sII", header[:12])
    if command != b"CNXN":
        return header
    return header[:8] + struct.pack("<I", min(longest, largest)) + header[12:]


def exactly(source, size):
    data = b""
    while len(data) < size:
        part = source.recv(size - len(data))
        if not part:
            raise ConnectionError
        data += part
    return data


def first_message(source):
    return limited(exactly(source, HEADER))


def first_request(console):
    """The first request of a connection to the adb server (four hex digits of length, then the words): the emulator's
    own ports in it are read as those adb knows it by."""
    names = {str(console + BEHIND + n).encode(): str(console + n).encode() for n in (0, 1)}
    def read(source):
        size = exactly(source, 4)
        words = exactly(source, int(size, 16))
        for own, known in names.items():
            for before in (b"emulator-", b"emulator:"):
                words = words.replace(before + own, before + known)
        return size + words
    return read


def pump(source, sink, first=None):
    try:
        if first:
            sink.sendall(first(source))
        while data := source.recv(1 << 18):
            sink.sendall(data)
    except (OSError, ValueError):
        pass
    for end in (source, sink):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def carry(near, port, first):
    with near:
        try:
            far = socket.create_connection(("127.0.0.1", port))
        except OSError:
            return   # the emulator does not listen yet: adb asks again
        with far:
            for end in (near, far):
                end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            back = threading.Thread(target=pump, args=(far, near), daemon=True)
            back.start()
            pump(near, far, first)
            back.join()


def serve(listener, port, first=first_message):
    while True:
        near, _ = listener.accept()
        threading.Thread(target=carry, args=(near, port, first), daemon=True).start()


def main(console, server):
    near = [socket.create_server(("127.0.0.1", port)) for port in (console + 1, console + BEHIND + 2)]
    threading.Thread(target=serve, args=(near[1], server, first_request(console)), daemon=True).start()
    serve(near[0], console + BEHIND + 1)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(os.environ.get("ANDROID_ADB_SERVER_PORT", 5037)))
