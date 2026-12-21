"""Exercise native QML subprocess paths without touching desktop/chat state."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


FIXTURE = r'''#!{python}
import json
import os
from pathlib import Path
import sys
import time

chats = Path(sys.argv[0]).name == "opencode-context-chats"
owner = sys.argv[sys.argv.index("--owner" if chats else "--context") + 1]
if owner == "old":
    time.sleep(0.6)
if chats:
    if owner == "failed":
        print("Fixture failure", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(dict(
        context_id="wrong" if owner == "mismatch" else owner,
        chats=[] if owner == "empty" else [dict(title="STALE chat" if owner == "old" else "Newest <chat>")],
        total=0 if owner == "empty" else 2, errors=[])))
else:
    request = json.load(sys.stdin)
    status = request["status"]
    title = "STALE task" if owner == "old" else "Active task" if status == "In-Progress" else "Queued task"
    print(json.dumps(dict(context_id=owner, notes=[dict(title=title, status=status)], next_offset=None)))
'''


class ActivityTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("qs"), "Requires Quickshell")
    def test_native_preview(self):
        with tempfile.TemporaryDirectory(prefix="context-activity-", dir="/tmp/opencode") as tmp:
            root = Path(tmp)
            for name in ("opencode-context-chats", "context-notes"):
                executable = root / name
                executable.write_text(FIXTURE.replace("{python}", shutil.which("python3")))
                executable.chmod(0o755)
            env = os.environ | {
                "PATH": str(root) + os.pathsep + os.environ["PATH"],
                "HYPRLAND_INSTANCE_SIGNATURE": "context-activity-test",
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_STATE_HOME": str(root / "state"),
                "QT_QPA_PLATFORM": "offscreen",
            }
            result = subprocess.run(
                ["qs", "-p", str(Path(__file__).with_suffix(".qml"))],
                env=env, text=True, capture_output=True, timeout=12)
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertNotIn("FAILED:", output)
            self.assertNotIn("ReferenceError", output)
            self.assertIn("Context activity: chat-first layout", output)


if __name__ == "__main__":
    unittest.main()
