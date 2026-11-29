"""Margin-mode dock and Kanban regression on a live Wayland backend."""
import os
from pathlib import Path
import subprocess
import unittest


@unittest.skipUnless(os.environ.get("WAYLAND_DISPLAY"), "Wayland backend required")
class MarginVisibilityTests(unittest.TestCase):
    def test_margin_visibility(self):
        result = subprocess.run(
            ["quickshell", "-p", str(Path(__file__).with_suffix(".qml")), "--no-color"],
            capture_output=True, text=True, timeout=15,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn("FAILED:", output)
        self.assertNotIn("Binding loop", output)
        self.assertIn("PASS: margin toggle dock and kanban visibility", output)


if __name__ == "__main__":
    unittest.main()
