#!/usr/bin/env python3
"""Opt-in live regression: briefly disconnects the Mac's physical displays.

Run MACBOOK_DISPLAY_TEST=1 python3 -m unittest discover -s this-directory.
Requires SSH m1, BetterDisplay Pro, and no existing remote display session.
"""
import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import unittest


@unittest.skipUnless(os.environ.get("MACBOOK_DISPLAY_TEST") == "1", "live Mac display test")
class DisplaySessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).with_name("display-session.swift").read_bytes()
        digest = hashlib.sha256(source).hexdigest()[:16]
        cls.helper = f'"$HOME/.local/share/macbook-remote/display-session-{digest}"'
        subprocess.run(["ssh", "m1", f"/usr/bin/swiftc - -o {cls.helper}"],
                       input=source, check=True, timeout=120)

    def inspect(self):
        result = subprocess.check_output(["ssh", "m1", f"{self.helper} --inspect"], timeout=20)
        return json.loads(result)["displays"]

    def receive(self):
        reply = self.messages.get(timeout=45)
        self.assertIsNotNone(reply, "helper exited without a reply")
        return json.loads(reply)

    def setUp(self):
        # Compare real awake layouts, not macOS's temporary sleep-proxy IDs.
        baseline = subprocess.check_output(
            ["ssh", "m1", f"/usr/bin/caffeinate -du -t 3 & sleep 1; {self.helper} --inspect; wait"],
            timeout=10)
        self.before = json.loads(baseline)["displays"]
        if self._testMethodName == "test_start_with_displays_asleep":
            subprocess.run(["ssh", "m1", "/usr/bin/pmset displaysleepnow"], check=True, timeout=10)
        self.process = subprocess.Popen(["ssh", "m1", self.helper], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, bufsize=1)
        self.messages = queue.Queue()

        def read():
            for line in self.process.stdout:
                self.messages.put(line)
            self.messages.put(None)

        threading.Thread(target=read, daemon=True).start()
        self.addCleanup(self.restore)
        reply = self.receive()
        self.assertTrue(reply.get("physicalDisplaysOff"), reply)

    def send(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()

    def restore(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
        self.process.wait(timeout=25)
        self.process.stdout.close()
        self.assertEqual(self.inspect(), self.before, "physical layout not restored")

    def test_resize_and_eof(self):
        for width, height in [(3840, 2160), (1164, 1662), (1920, 1080),
                              (2342, 1662), (1280, 800), (3840, 2160)]:
            self.send(f"{width} {height}")
            self.assertEqual(self.receive(), {"width": width, "height": height})
            displays = self.inspect()
            self.assertEqual(len(displays), 1)
            self.assertTrue(displays[0]["main"])
            self.assertFalse(displays[0]["builtin"])
            self.assertEqual((displays[0]["width"], displays[0]["height"]), (width, height))
            self.send("ping")

    def test_sigterm_restores(self):
        # Signal the exact remote helper, not SSH (which can leave a live channel).
        name = self.helper.split("/")[-1].rstrip('"')
        subprocess.run(["ssh", "m1", f"pkill -TERM -x {name}"], check=True, timeout=10)
        self.process.wait(timeout=25)

    def test_start_with_displays_asleep(self):
        self.send("1920 1080")
        self.assertEqual(self.receive(), {"width": 1920, "height": 1080})
        self.send("ping")

    def test_invalid_resize_restores(self):
        self.send("1 1")
        self.assertIn("error", self.receive())
        self.process.wait(timeout=25)


if __name__ == "__main__":
    unittest.main()
