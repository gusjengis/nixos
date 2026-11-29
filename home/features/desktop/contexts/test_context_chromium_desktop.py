"""Opt-in real Chromium acceptance using only disposable profiles and contexts.

CONTEXT_CHROMIUM_DESKTOP_TESTS=1 python3 -m unittest test_context_chromium_desktop.py
Requires deployed native messaging registration and Python with notebook deps.
No debugging port, network page, user browser profile or user tmux discovery.
"""

import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

import context_chromium as browser
import contextctl as ctl
import persistence


@unittest.skipUnless(os.environ.get("CONTEXT_CHROMIUM_DESKTOP_TESTS") == "1",
                     "set CONTEXT_CHROMIUM_DESKTOP_TESTS=1 for disposable browser acceptance")
class ChromiumDesktopTests(unittest.TestCase):
    def wait(self, label, action, timeout=25):
        deadline, last = time.monotonic() + timeout, None
        while time.monotonic() < deadline:
            try:
                value = action()
                if value:
                    return value
            except (ctl.ContextError, OSError) as exc:
                last = str(exc)
            time.sleep(.1)
        self.fail(f"{label}: {last}; artifacts: {self.base}")

    def test_browser_only_contexts_close_reopen_and_retry(self):
        self.base = Path(tempfile.mkdtemp(prefix="chromium-context-", dir="/tmp/opencode"))
        actual_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        prior_active = ctl.snapshot()["active"]
        # Short path matters: the Hyprland Unix socket must fit sockaddr_un.
        runtime = Path(tempfile.mkdtemp(prefix="b-", dir="/tmp/opencode"))
        (self.base / "runtime").symlink_to(runtime)
        for name in ("hypr", os.environ["WAYLAND_DISPLAY"], f"hyprland-sessions-{ctl.signature()}.json"):
            (runtime / name).symlink_to(actual_runtime / name)
        host = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / \
            "chromium/NativeMessagingHosts/org.desktop_contexts.chromium.json"
        self.assertTrue(host.exists(), "Deploy Home Manager native registration first")
        profile = self.base / "profile"
        for directory in (profile / "NativeMessagingHosts", self.base / "config/chromium/NativeMessagingHosts"):
            directory.mkdir(parents=True)
            (directory / host.name).symlink_to(host)
        owned_runtimes, process = [], None
        extension = Path(__file__).parent / "chromium"
        helpers = []
        def helper_spawn(arguments):
            helpers.append(subprocess.Popen([
                *arguments, f"--user-data-dir={profile}", f"--load-extension={extension}",
                f"--disable-extensions-except={extension}", "--no-first-run", "--disable-background-networking",
            ], env=dict(os.environ), stdout=log, stderr=log))
        with patch.dict(os.environ, {
            "XDG_RUNTIME_DIR": str(runtime), "XDG_STATE_HOME": str(self.base / "state"),
            "CONTEXT_ROOT": str(self.base / "contexts"), "XDG_CONFIG_HOME": str(self.base / "config"),
        }), (self.base / "chromium.log").open("w") as log, patch.object(ctl, "spawn", side_effect=helper_spawn):
            def new_runtime(context):
                with ctl.mutation_lock():
                    _, rid, _ = ctl.prepare_open(context["id"])
                owned_runtimes.append(rid)
                persistence.set_lifecycle(context, "open")
                return rid

            try:
                contexts = [ctl.create(f"Browser acceptance {uuid.uuid4().hex[:8]} {i}") for i in range(2)]
                a, b = [ctl.selected_context(c["id"]) for c in contexts]
                ra, rb = [new_runtime(c) for c in (a, b)]
                browser.restore(a, ra)
                browser.restore(b, rb)
                page = self.base / "test.html"
                page.write_text("<!doctype html><title>Context acceptance</title><p>Disposable test</p>")
                command = [str(Path.home() / ".nix-profile/bin/chromium"), f"--user-data-dir={profile}",
                           f"--load-extension={extension}", f"--disable-extensions-except={extension}",
                           "--no-first-run", "--no-default-browser-check", "--password-store=basic",
                           "--disable-sync", "--disable-background-networking", "--new-window", page.as_uri()]
                process = subprocess.Popen(command, env=dict(os.environ), stdout=log, stderr=log)
                self.wait("native bridge connected", lambda: browser.endpoint().exists())
                initial = self.wait("initial snapshot", lambda: browser.request("snapshot"))
                self.assertEqual(len(initial), 1)
                browser.checkpoint(b["id"])
                self.assertEqual(len(ctl.read_json(browser.saved_path(b))["windows"]), 1)
                # Even while a restore rule is armed, an unrelated ordinary
                # window from this same Chromium process must map normally.
                token = "context-window-" + str(uuid.uuid4())
                ctl.evaluate("local m=require('context-browser'); m.begin(" + ctl.lua_string(rb)
                             + "); m.arm(" + ctl.lua_string(rb) + ",1," + ctl.lua_string(token) + ")")
                try:
                    subprocess.run([*command[:-1], page.as_uri() + "?unrelated"], stdout=log, stderr=log, timeout=10, check=True)
                    observed = self.wait("unrelated window mapped", lambda: (items if len(items := browser.request("snapshot")) == 2 else None))
                    unrelated = next(w for w in observed if w["address"] != initial[0]["address"])
                    client = next(c for c in ctl.clients() if c["address"] == unrelated["address"])
                    self.assertNotEqual(client["workspace"]["name"], "special:context-browser-restore")
                    ctl.evaluate("assert(hl.dispatch(hl.dsp.window.close({window=" + ctl.lua_string("address:" + unrelated["address"]) + "})).ok)")
                    self.wait("unrelated window closed", lambda: len(browser.request("snapshot")) == 1)
                finally:
                    ctl.evaluate("require('context-browser').abort(" + ctl.lua_string(rb) + ")")
                ctl.evaluate("require('sessions').switch(" + ctl.lua_string(ra) + ")")
                tabs = [{"url": page.as_uri() + f"?tab={i}", "pinned": i == 0, "active": i == 1}
                        for i in range(3)]
                desired = {"version": 1, "windows": [{"id": str(uuid.uuid4()), "tabs": tabs,
                    "workspace": {"role": None, "slot": 2}, "monitor": browser.monitors()[0]["name"],
                    "floating": False, "order": 0, "geometry": [.5, 0, .5, 1],
                    "fullscreen": 0, "fullscreen_client": 0}]}
                right_id = desired["windows"][0]["id"]
                left = dict(desired["windows"][0], id=str(uuid.uuid4()), order=1, geometry=[0, 0, .5, 1])
                left_id = left["id"]
                desired["windows"].append(left)

                def assert_tile_order(items):
                    by_id = {item["logicalId"]: item["address"] for item in items}
                    clients = {client["address"]: client for client in ctl.clients()}
                    self.assertLess(clients[by_id[left_id]]["at"][0], clients[by_id[right_id]]["at"][0])
                    self.assertFalse(clients[by_id[left_id]]["floating"])
                    self.assertFalse(clients[by_id[right_id]]["floating"])
                browser.set_phase(a, ra, "restoring")
                ctl.atomic_json(browser.saved_path(a), desired)
                browser.restore(a, ra)
                browser.checkpoint(a["id"])
                saved = ctl.read_json(browser.saved_path(a))
                self.assertEqual(saved["windows"][0]["tabs"], tabs)
                self.assertEqual(saved["windows"][0]["workspace"]["slot"], 2)
                initial_restored = browser.request("snapshot")
                self.assertEqual(len(initial_restored), 3)
                assert_tile_order(initial_restored)
                # Narrow discovery to our browser-only fixture: exercise the real
                # close barrier without contacting any user terminal server.
                with patch.object(persistence, "context_servers", return_value=[]):
                    ctl.close_context(ra)
                self.wait("A closed; B retained", lambda: len(browser.request("snapshot")) == 1)
                self.wait("A runtime fully closed", lambda: not any(s["id"] == ra for s in ctl.snapshot()["sessions"]))
                self.assertEqual(ctl.read_json(browser.saved_path(a))["windows"][0]["tabs"], tabs)
                ra2 = new_runtime(a)
                ctl.restore_context(a["id"], ra2)
                after = browser.request("snapshot")
                self.assertEqual(len(after), 3)
                assert_tile_order(after)
                restored = next(w for w in after if w["logicalId"] == saved["windows"][0]["id"])
                self.assertEqual(restored["tabs"], tabs)
                client = next(c for c in ctl.clients() if c["address"] == restored["address"])
                self.assertTrue(client["workspace"]["name"].endswith("-2"))
                browser.restore(a, ra2)
                self.assertEqual(len(browser.request("snapshot")), 3, "Duplicate windows on retry")
                # Cold startup must launch the extension from no browser process.
                # Rewrite only the profile of the real launch; never start the
                # user's default profile from this disposable acceptance test.
                browser.checkpoint(a["id"])
                browser.set_phase(a, ra2, "restoring")
                browser.set_phase(b, rb, "restoring")
                process.terminate()
                process.wait(timeout=10)
                self.wait("old bridge exited", lambda: not browser.endpoint().exists())
                launched = []
                def cold_spawn(arguments):
                    launched.append(subprocess.Popen([
                        *arguments, f"--user-data-dir={profile}", f"--disable-extensions-except={extension}",
                        "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                    ], env=dict(os.environ), stdout=log, stderr=log))
                    self.wait("bootstrap connected", lambda: browser.endpoint().exists())
                    boot = self.wait("bootstrap mapped", lambda: [c for c in ctl.clients()
                                     if persistence.descendant(c.get("pid", 0), launched[-1].pid)])
                    self.assertTrue(all(c["workspace"]["name"] == "special:context-browser-restore" for c in boot))
                try:
                    with patch.object(ctl, "spawn", side_effect=cold_spawn):
                        browser.restore(a, ra2)
                finally:
                    if launched:
                        process = launched[0]
                self.assertEqual(len(launched), 1)
                cold = browser.request("snapshot")
                self.assertEqual(len(cold), 2, cold)
                self.assertEqual(cold[0]["tabs"], tabs)
                assert_tile_order(cold)
            finally:
                for rid in reversed(owned_runtimes):
                    if any(s["id"] == rid for s in ctl.snapshot()["sessions"]):
                        ctl.evaluate("require('context-terminals').close_checkpointed(" + ctl.lua_string(rid) + ",{})")
                if process is not None and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
                for helper in helpers:
                    helper.wait(timeout=10)
                ctl.evaluate("require('sessions').switch(" + ctl.lua_string(prior_active) + ")")
                print(f"Chromium acceptance artifacts: {self.base}")


if __name__ == "__main__":
    unittest.main()
