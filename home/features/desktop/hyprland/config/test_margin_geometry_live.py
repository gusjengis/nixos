"""Opt-in compositor acceptance: real tiled windows must not resize on focus.

Run with RUN_MARGIN_GEOMETRY_LIVE=1. Creates three temporary Kitty windows on
isolated workspaces, restores the original workspace, closes only test windows.
"""
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
import uuid


def query(command):
    return json.loads(subprocess.check_output(["hyprctl", "-j", command], text=True))


def evaluate(code):
    result = subprocess.check_output(["hyprctl", "eval", code], text=True)
    if result.strip() != "ok":
        raise AssertionError(result)


@unittest.skipUnless(os.environ.get("RUN_MARGIN_GEOMETRY_LIVE") == "1", "opt-in live desktop test")
class MarginGeometryLiveTests(unittest.TestCase):
    def test_geometry_stays_workspace_local(self):
        original = next(m for m in query("monitors") if m["focused"])
        initial_focus = next((w["address"] for w in query("clients") if w["focusHistoryID"] == 0), None)
        token = "margin-regression-" + uuid.uuid4().hex[:10]
        names = [token + "-a", token + "-b"]
        special = token + "-special"
        windows = {}

        def select(name):
            selector = name if name.isdigit() else "name:" + name
            evaluate("hl.get_active_monitor():set_workspace(" + json.dumps(selector) + ")")

        def test_windows():
            return {w["class"]: w for w in query("clients") if w["class"] in [*names, special]}

        def geometry():
            return {name: (tuple(w["at"]), tuple(w["size"])) for name, w in test_windows().items()}

        def stable(expected):
            deadline = time.monotonic() + 0.6
            while time.monotonic() < deadline:
                self.assertEqual(geometry(), expected, "Workspace focus changed tiled window geometry")
                time.sleep(0.02)

        try:
            evaluate("hl.get_active_monitor():set_special_workspace(nil)")
            for name in [*names, special]:
                command = "kitty --class " + name + " --title " + name + " sleep 120"
                selector = ("special:" if name == special else "name:") + name
                evaluate("hl.exec_cmd(" + json.dumps(command) + ", {workspace = "
                         + json.dumps(selector + " silent") + ", no_initial_focus = true})")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                windows = test_windows()
                if len(windows) == 3:
                    break
                time.sleep(0.05)
            self.assertEqual(len(windows), 3, "All test windows must map")
            select(names[0])
            time.sleep(0.3)
            initial = geometry()
            evaluate("require('monitor-modes').toggle()")
            time.sleep(0.3)
            expected = geometry()
            self.assertNotEqual(expected[names[0]], initial[names[0]], "Toggle must resize targeted workspace")
            self.assertEqual(expected[names[1]], initial[names[1]], "Toggle must NEVER resize another workspace")
            print("Geometry after toggle:", expected, flush=True)
            for name in [names[1], names[0], names[1], names[0]]:
                select(name)
                stable(expected)
                state = json.loads((Path(os.environ["XDG_RUNTIME_DIR"]) / "hyprland-monitor-modes.json").read_text())
                self.assertEqual(state["hugeMargins"][original["name"]], name == names[1])
            evaluate("hl.get_active_monitor():set_special_workspace(" + json.dumps(special) + ")")
            stable(expected)
            evaluate("require('monitor-modes').toggle()")
            time.sleep(0.3)
            special_off = geometry()
            for name in names:
                self.assertEqual(special_off[name], expected[name], "Special toggle must not resize regular workspaces")
            self.assertNotEqual(special_off[special], expected[special], "Special toggle must resize special workspace only")
            evaluate("hl.get_active_monitor():set_special_workspace(nil)")
            stable(special_off)
            evaluate("hl.get_active_monitor():set_special_workspace(" + json.dumps(special) + ")")
            stable(special_off)
            evaluate("require('monitor-modes').toggle()")
            evaluate("hl.get_active_monitor():set_special_workspace(nil)")
            stable(expected)
            evaluate("require('monitor-modes').toggle()")
            time.sleep(0.3)
            self.assertEqual(geometry(), initial, "Restoring margins must restore only target geometry")
            print("PASS: real windows keep identical geometry through regular and special workspace switches", flush=True)
        finally:
            select(original["activeWorkspace"]["name"])
            if original["specialWorkspace"]["name"]:
                evaluate("hl.get_active_monitor():set_special_workspace("
                         + json.dumps(original["specialWorkspace"]["name"]) + ")")
            for window in test_windows().values():
                evaluate("hl.dispatch(hl.dsp.window.close({window = "
                         + json.dumps("address:" + window["address"]) + "}))")
            if initial_focus:
                evaluate("hl.dispatch(hl.dsp.focus({window = " + json.dumps("address:" + initial_focus) + "}))")


if __name__ == "__main__":
    unittest.main()
