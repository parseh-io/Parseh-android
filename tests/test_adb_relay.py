# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/adb_relay.py: only the computer's longest message changes, and an end on one side is an end on the other."""
import socket
import struct
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import adb_relay


def message(command, arg0, arg1, data=b""):
    number = struct.unpack("<I", command)[0]
    return struct.pack("<4sIIIII", command, arg0, arg1, len(data), sum(data), number ^ 0xFFFFFFFF) + data


class Relay(unittest.TestCase):
    def setUp(self):
        self.emulator = socket.create_server(("127.0.0.1", 0))
        front = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(self.emulator.close)
        self.addCleanup(front.close)
        threading.Thread(target=self.quietly, args=(front, self.emulator.getsockname()[1]), daemon=True).start()
        self.adb = socket.create_connection(front.getsockname(), timeout=5)
        self.addCleanup(self.adb.close)
        self.emulator.settimeout(5)

    @staticmethod
    def quietly(front, port):
        try:
            adb_relay.serve(front, port)
        except OSError:
            pass   # the test closed it

    def read(self, end, size):
        data = b""
        while len(data) < size:
            part = end.recv(size - len(data))
            self.assertTrue(part, "the connection ended early")
            data += part
        return data

    def test_only_the_longest_message_is_lowered(self):
        first = message(b"CNXN", 0x01000001, 1 << 20, b"host::features=shell_v2")
        later = message(b"WRTE", 7, 1 << 20, bytes(range(256)) * 40)
        self.adb.sendall(first + later)
        guest, _ = self.emulator.accept()
        with guest:
            guest.settimeout(5)
            got = self.read(guest, len(first) + len(later))
            self.assertEqual(struct.unpack("<I", got[8:12])[0], 32768)
            self.assertEqual(got[:8] + got[12:], first[:8] + first[12:] + later)
            answer = message(b"CNXN", 0x01000001, 1 << 20, b"device::") + b"x" * 300000
            threading.Thread(target=guest.sendall, args=(answer,), daemon=True).start()
            self.assertEqual(self.read(self.adb, len(answer)), answer)

    def test_a_smaller_limit_stays(self):
        self.assertEqual(adb_relay.limited(message(b"CNXN", 1, 4096)), message(b"CNXN", 1, 4096))

    def test_an_end_on_the_emulators_side_reaches_adb(self):
        self.adb.sendall(message(b"CNXN", 1, 1 << 20))
        guest, _ = self.emulator.accept()
        guest.close()
        self.assertEqual(self.adb.recv(1), b"")

    def test_the_emulators_words_to_the_adb_server_name_the_port_adb_knows(self):
        near, far = socket.socketpair()
        with near, far:
            for said, told in ((b"host:emulator:5755", b"host:emulator:5555"),
                               (b"host:tport:serial:emulator-5754", b"host:tport:serial:emulator-5554"),
                               (b"host:version", b"host:version")):
                near.sendall(b"%04x" % len(said) + said)
                self.assertEqual(adb_relay.first_request(5554)(far), b"%04x" % len(told) + told)


if __name__ == "__main__":
    unittest.main()
