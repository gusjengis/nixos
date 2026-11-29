import base64
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import uuid

import context_chromium as browser
import contextctl as ctl


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.env = patch.dict(os.environ, {
            "HOME": str(self.base / "home"), "XDG_STATE_HOME": str(self.base / "state"),
            "XDG_RUNTIME_DIR": str(self.base), "HYPRLAND_INSTANCE_SIGNATURE": "browser-test",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.contexts = [{"id": str(uuid.uuid4()), "path": str(self.base / name)} for name in ("one", "two")]
        self.mappings = {c["id"]: str(i) for i, c in enumerate(self.contexts)}
        self.live = {"sessions": [{"id": "0", "windows": ["0xa"]}, {"id": "1", "windows": ["0xb"]}]}
        self.clients = [dict(address=address, pid=i + 10, **{
            "class": "chromium", "title": "Same title", "at": [0, 0], "size": [800, 600],
            "monitor": 0, "workspace": {"name": f"session-{i}-abc-{i + 1}"},
        }) for i, address in enumerate(("0xa", "0xb"))]
        self.outputs = [{"id": 0, "name": "DP-1", "width": 1920, "height": 1080, "scale": 1}]
        for target, value in (("snapshot", self.live), ("clients", self.clients),
                              ("known_contexts", self.contexts), ("local_state", {"mappings": self.mappings}),
                              ("signature", "browser-test")):
            p = patch.object(ctl, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(browser, "monitors", return_value=self.outputs)
        p.start()
        self.addCleanup(p.stop)
        self.windows = [{"logicalId": str(uuid.uuid4()), "address": c["address"], "pid": c["pid"],
                         "tabs": [{"url": f"https://example.com/{i}", "active": True, "pinned": True}]}
                        for i, c in enumerate(self.clients)]

    def saved(self, index=0):
        return ctl.read_json(browser.saved_path(self.contexts[index]), {})

    def test_manifest_key_matches_native_origin(self):
        manifest = json.loads((Path(__file__).parent / "chromium/manifest.json").read_text())
        digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
        extension_id = "".join(chr(97 + int(c, 16)) for c in digest)
        self.assertEqual(browser.ORIGIN, f"chrome-extension://{extension_id}/")
        self.assertEqual(manifest["incognito"], "not_allowed")
        self.assertNotIn("history", manifest["permissions"])

    def test_complete_snapshot_isolated_by_ownership_not_title(self):
        browser.save_windows(self.windows)
        for i in range(2):
            saved = self.saved(i)
            self.assertEqual(len(saved["windows"]), 1)
            self.assertEqual(saved["windows"][0]["tabs"], self.windows[i]["tabs"])
            self.assertEqual(saved["windows"][0]["workspace"]["slot"], i + 1)
            self.assertEqual(browser.saved_path(self.contexts[i]).stat().st_mode & 0o777, 0o600)

    def test_closed_window_removed_and_empty_context_saved(self):
        browser.save_windows(self.windows)
        browser.save_windows(self.windows[1:])
        self.assertEqual(self.saved()["windows"], [])
        self.assertEqual(len(self.saved(1)["windows"]), 1)

    def test_last_window_close_before_debounce_clears_snapshot(self):
        browser.save_windows(self.windows)
        self.live["sessions"][0]["windows"] = []
        browser.checkpoint(self.contexts[0]["id"])
        self.assertEqual(self.saved()["windows"], [])
        self.assertEqual(len(self.saved(1)["windows"]), 1)

    def test_invalid_capture_does_not_replace_previous(self):
        browser.save_windows(self.windows)
        previous = self.saved()
        self.windows[0]["pid"] += 1
        with self.assertRaises(ctl.ContextError):
            browser.save_windows(self.windows)
        self.assertEqual(self.saved(), previous)

    def test_closed_context_not_erased_by_teardown_events(self):
        browser.save_windows(self.windows)
        ctl.atomic_json(ctl.state_root() / "terminal/lifecycle.json", {self.contexts[0]["id"]: "closed"})
        browser.save_windows([])
        self.assertEqual(len(self.saved()["windows"]), 1)
        self.assertEqual(self.saved(1)["windows"], [])

    def test_new_runtime_and_failed_restore_preserve_saved_state(self):
        browser.save_windows(self.windows)
        previous = self.saved()
        self.mappings[self.contexts[0]["id"]] = "new"
        self.live["sessions"][0]["id"] = "new"
        browser.save_windows([])
        self.assertEqual(self.saved(), previous)
        browser.set_phase(self.contexts[0], "new", "failed")
        browser.save_windows([])
        self.assertEqual(self.saved(), previous)

    def test_unowned_window_never_saved(self):
        self.live["sessions"][0]["windows"] = []
        browser.save_windows(self.windows)
        self.assertFalse(browser.saved_path(self.contexts[0]).exists())

    def test_special_role_and_rotated_monitor_geometry(self):
        self.clients[0]["workspace"]["name"] = "special:session-0-browser"
        self.outputs[0]["transform"] = 1
        browser.save_windows(self.windows)
        saved = self.saved()["windows"][0]
        self.assertEqual(saved["workspace"], {"role": "browser", "slot": 1})
        self.assertAlmostEqual(saved["geometry"][2], 800 / 1080)

    def test_missing_extension_blocks_browser_close_not_terminal_only(self):
        with self.assertRaisesRegex(ctl.ContextError, "not connected"):
            browser.checkpoint(self.contexts[0]["id"])
        self.live["sessions"][0]["windows"] = []
        browser.checkpoint(self.contexts[0]["id"])

    def test_restore_reuses_placement_and_missing_monitor_fallback(self):
        browser.save_windows(self.windows)
        saved = self.saved()
        saved["windows"][0]["monitor"] = "missing"
        ctl.atomic_json(browser.saved_path(self.contexts[0]), saved)
        with patch.object(browser, "endpoint", return_value=self.base), \
             patch.object(browser, "request", side_effect=lambda op, **kw: {"quietRestore": 1} if op == "capabilities"
                          else {"address": "0xa", "pid": 10}) as request, \
             patch.object(ctl, "spawn"), \
             patch.object(ctl, "evaluate") as evaluate:
            browser.restore(self.contexts[0], "0")
        self.assertEqual(request.call_args.args, ("restore",))
        statements = [call.args[0] for call in evaluate.call_args_list]
        self.assertTrue(any("context-browser" in statement and ".commit(" in statement for statement in statements))
        self.assertTrue(any(ctl.lua_string("DP-1") in statement for statement in statements))
        self.assertTrue(any(".view(" in statement for statement in statements))
        self.assertEqual(ctl.read_json(browser.phases_path())[self.contexts[0]["id"]]["phase"], "ready")

    def test_restore_failure_pauses_saves_and_keeps_checkpoint(self):
        browser.save_windows(self.windows)
        previous = self.saved()
        with patch.object(browser, "endpoint", return_value=self.base), \
             patch.object(ctl, "spawn"), patch.object(ctl, "evaluate"), \
             patch.object(browser, "request", side_effect=[{"quietRestore": 1}, ctl.ContextError("unavailable")]):
            with self.assertRaisesRegex(ctl.ContextError, "unavailable"):
                browser.restore(self.contexts[0], "0")
        browser.save_windows([])
        self.assertEqual(self.saved(), previous)

    def test_old_extension_rejected_before_reconstructing_windows(self):
        browser.save_windows(self.windows)
        previous = self.saved()
        with patch.object(browser, "endpoint", return_value=self.base), \
             patch.object(ctl, "spawn"), patch.object(ctl, "evaluate") as evaluate, \
             patch.object(browser, "request", return_value={}) as request:
            with self.assertRaisesRegex(ctl.ContextError, "Restart Chromium"):
                browser.restore(self.contexts[0], "0")
        self.assertEqual(request.call_args.args, ("capabilities",))
        self.assertFalse(any(".begin(" in call.args[0] for call in evaluate.call_args_list))
        self.assertEqual(self.saved(), previous)

    def test_restore_identification_requires_initial_title_and_staging(self):
        token = "context-window-" + str(uuid.uuid4())
        self.clients[0]["title"] = token + " - Chromium"
        with self.assertRaisesRegex(ctl.ContextError, "staging"):
            browser.identify(token, initial=True)
        self.clients[0]["initialTitle"] = token + " - Chromium"
        self.clients[0]["workspace"]["name"] = "special:context-browser-restore"
        self.assertEqual(browser.identify(token, initial=True)["address"], "0xa")

    def test_native_identification_requires_unique_random_token(self):
        token = "context-window-" + str(uuid.uuid4())
        self.clients[1]["title"] = token + " - Chromium"
        self.assertEqual(browser.identify(token), {"address": "0xb", "pid": 11})
        with self.assertRaisesRegex(ctl.ContextError, "Invalid window"):
            browser.identify("Same title")

    def test_native_protocol_bounds_and_truncation(self):
        for message in (b"x", struct.pack("<I", browser.MAX_MESSAGE + 1), struct.pack("<I", 10) + b"{}"):
            with self.subTest(message=message), self.assertRaises(ctl.ContextError):
                browser.NativeHost(io.BytesIO(message), io.BytesIO()).read_messages()

    def test_native_protocol_identify_reply(self):
        payload = json.dumps({"id": "test", "op": "identify", "token": "token"}).encode()
        source, sink = io.BytesIO(struct.pack("<I", len(payload)) + payload), io.BytesIO()
        with patch.object(browser, "identify", return_value={"address": "0xa", "pid": 10}):
            browser.NativeHost(source, sink).read_messages()
        length, = struct.unpack("<I", sink.getvalue()[:4])
        reply = json.loads(sink.getvalue()[4:])
        self.assertEqual(length, len(sink.getvalue()) - 4)
        self.assertEqual(reply["result"]["address"], "0xa")


if __name__ == "__main__":
    unittest.main()
