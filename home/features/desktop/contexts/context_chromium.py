#!/usr/bin/env python3
"""Chromium's extension owns tabs; desktop contexts own durable state/placement."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
import uuid
from urllib.parse import urlsplit

import contextctl as ctl

HOST = "org.desktop_contexts.chromium"
ORIGIN = "chrome-extension://fkampjjiakeipdedibbocakcahahehpa/"
MAX_MESSAGE = 1024 * 1024
CLASSES = {"chromium", "chromium-browser"}


def endpoint():
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "context-chromium.sock"


def saved_path(context):
    return Path(context["path"]) / ".context/state/browser.json"


@contextmanager
def lock(name="browser.lock"):
    ctl.state_root().mkdir(parents=True, exist_ok=True, mode=0o700)
    with (ctl.state_root() / name).open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def phases_path():
    return ctl.state_root() / "browser-runtime.json"


def set_phase(context, runtime_id, phase):
    with lock():
        phases = ctl.read_json(phases_path(), {})
        phases[context["id"]] = {"runtime": runtime_id, "signature": ctl.signature(), "phase": phase}
        ctl.atomic_json(phases_path(), phases)


def validate_tabs(tabs):
    if not isinstance(tabs, list) or not tabs or len(tabs) > 10000:
        raise ctl.ContextError("Invalid browser tab list")
    result = []
    for tab in tabs:
        url = tab.get("url") if isinstance(tab, dict) else None
        if not isinstance(url, str) or not url or len(url) > 65536 or "\0" in url:
            raise ctl.ContextError("Invalid browser tab URL")
        # Transient page URLs cannot reliably survive browser/process restart.
        if urlsplit(url).scheme not in {"http", "https", "file", "chrome", "about", "chrome-extension"}:
            url = "about:blank"
        result.append({"url": url, "pinned": bool(tab.get("pinned")), "active": bool(tab.get("active"))})
    if sum(tab["active"] for tab in result) != 1:
        raise ctl.ContextError("Browser window must have exactly one active tab")
    return result


def placement(client, runtime_id, monitors, index):
    monitor = next((m for m in monitors if m["id"] == client.get("monitor")), None)
    if monitor is None:
        raise ctl.ContextError("Browser monitor unavailable during capture")
    workspace = client.get("workspace", {}).get("name", "")
    prefix = f"special:session-{runtime_id}-"
    role = workspace[len(prefix):] if workspace.startswith(prefix) else None
    match = re.fullmatch(rf"session-{re.escape(runtime_id)}-[0-9a-f]+-(\d+)", workspace)
    slot = int(match[1]) if match else int(workspace) if workspace.isdigit() else 1
    width, height = monitor["width"], monitor["height"]
    if monitor.get("transform", 0) % 2:
        width, height = height, width
    width, height = width / monitor.get("scale", 1), height / monitor.get("scale", 1)
    return {"workspace": {"role": role, "slot": slot}, "monitor": monitor["name"],
            "floating": bool(client.get("floating")), "order": index,
            "geometry": [(client["at"][0] - monitor.get("x", 0)) / width,
                         (client["at"][1] - monitor.get("y", 0)) / height,
                         client["size"][0] / width, client["size"][1] / height],
            "fullscreen": client.get("fullscreen", 0),
            "fullscreen_client": client.get("fullscreenClient", 0)}


def monitors():
    import subprocess
    result = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True,
                            timeout=3, check=True, env=ctl.hyprctl_environment())
    return json.loads(result.stdout)


def desktop_view(runtime, session, outputs, active):
    result = []
    for output in outputs:
        slot = session.get("slots", {}).get(output["name"], 1)
        role = session.get("visible_specials", {}).get(output["name"])
        if active == runtime:
            workspace = output.get("activeWorkspace", {}).get("name", "")
            match = re.fullmatch(rf"session-{re.escape(runtime)}-[0-9a-f]+-(\d+)", workspace)
            if match:
                slot = int(match[1])
            special = output.get("specialWorkspace", {}).get("name", "")
            prefix = f"special:session-{runtime}-"
            role = special[len(prefix):] if special.startswith(prefix) else None
        result.append({"monitor": output["name"], "slot": slot, "role": role})
    return result


def save_windows(windows, only=None):
    """Publish complete observations only. Closed/restoring runtimes never erase state."""
    if not isinstance(windows, list):
        raise ctl.ContextError("Invalid Chromium snapshot")
    with lock():
        live = ctl.snapshot()
        clients = ctl.clients()
        outputs = monitors()
        mappings = ctl.local_state()["mappings"]
        phases = ctl.read_json(phases_path(), {})
        lifecycle = ctl.read_json(ctl.state_root() / "terminal/lifecycle.json", {})
        contexts = [c for c in ctl.known_contexts() if not only or c["id"] == only]
        observed = {}
        for item in windows:
            uuid.UUID(item["logicalId"])
            client = next((c for c in clients if c["address"] == item["address"]
                           and c["pid"] == item["pid"] and c.get("class", "").lower() in CLASSES), None)
            if client is None:
                raise ctl.ContextError("Chromium window changed during capture; previous snapshot retained")
            key = item["address"]
            if key in observed:
                raise ctl.ContextError("Duplicate Chromium window identity")
            observed[key] = (item, client, validate_tabs(item["tabs"]))
        for context in contexts:
            runtime = mappings.get(context["id"])
            session = next((s for s in live["sessions"] if s["id"] == runtime), None)
            if not session or lifecycle.get(context["id"]) == "closed":
                continue
            phase = phases.get(context["id"], {})
            same_runtime = phase.get("runtime") == runtime and phase.get("signature") == ctl.signature()
            if same_runtime and phase.get("phase") != "ready":
                continue
            if not same_runtime and saved_path(context).exists():
                continue  # Newly opened runtime hasn't consumed its saved snapshot yet.
            result = []
            owned = set(session.get("windows", []))
            candidates = [client for client in clients if client["address"] in owned]
            def rank(client):
                value = client.get("focusHistoryID", -1)
                return value if isinstance(value, int) and value >= 0 else float("inf")
            focused = min(candidates, key=rank)["address"] if candidates else None
            for address, (item, client, tabs) in observed.items():
                if address in owned:
                    result.append({"id": item["logicalId"], "tabs": tabs, "focused": address == focused,
                                   **placement(client, runtime, outputs, len(result))})
            value = {"version": 1, "windows": result,
                     "desktop": desktop_view(runtime, session, outputs, live.get("active"))}
            path = saved_path(context)
            if (result or path.exists()) and ctl.read_json(path, {}) != value:
                ctl.atomic_json(path, value)
                path.chmod(0o600)
            phases[context["id"]] = {"runtime": runtime, "signature": ctl.signature(), "phase": "ready"}
        ctl.atomic_json(phases_path(), phases)


def receive_line(connection):
    data = bytearray()
    while b"\n" not in data:
        chunk = connection.recv(65536)
        if not chunk:
            raise ctl.ContextError("Browser bridge disconnected")
        data.extend(chunk)
        if len(data) > MAX_MESSAGE:
            raise ctl.ContextError("Browser message too large")
    return json.loads(data.split(b"\n", 1)[0])


def request(op, **args):
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(45)
            connection.connect(str(endpoint()))
            _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid():
                raise ctl.ContextError("Browser bridge belongs to another user")
            payload = json.dumps({"op": op, **args}).encode() + b"\n"
            if len(payload) > MAX_MESSAGE:
                raise ctl.ContextError("Browser message too large")
            connection.sendall(payload)
            result = receive_line(connection)
            if "error" in result:
                raise ctl.ContextError(result["error"])
            return result["result"]
    except (OSError, ValueError) as exc:
        raise ctl.ContextError(f"Chromium context extension unavailable: {exc}") from exc


def checkpoint(context_id=None):
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return
    mappings = ctl.local_state()["mappings"]
    runtimes = {mappings.get(context_id)} if context_id else set(mappings.values())
    owned = {address for session in ctl.snapshot()["sessions"] if session["id"] in runtimes
             for address in session.get("windows", [])}
    browsers = [c for c in ctl.clients() if c.get("class", "").lower() in CLASSES and c["address"] in owned]
    if not browsers:
        # Terminal-only contexts must not depend on another context's browser.
        # Also commit intentional closure of the last browser before a pending
        # extension debounce can run, instead of resurrecting its old tabs.
        if any(saved_path(c).exists() for c in ctl.known_contexts() if not context_id or c["id"] == context_id):
            save_windows([], only=context_id)
        return
    if not endpoint().exists():
        # No browser at all is normal. Never silently close live Chromium without
        # an extension snapshot, even if an older browser.json exists.
        raise ctl.ContextError("Chromium context extension not connected; restart Chromium to enable persistence")
    save_windows(request("snapshot"), only=context_id)


def restore(context, runtime_id):
    # One extension connection serializes tab operations anyway. Keep its narrow
    # reusable compositor rule pool exclusive without blocking snapshot writes.
    with lock("browser-restore.lock"):
        _restore(context, runtime_id)


def require_quiet_bridge():
    try:
        if request("capabilities").get("quietRestore") != 1:
            raise ctl.ContextError("Old Chromium restore extension")
    except ctl.ContextError as exc:
        raise ctl.ContextError("Restart Chromium to load quiet context restoration") from exc


def _restore(context, runtime_id):
    saved = ctl.read_json(saved_path(context), {})
    set_phase(context, runtime_id, "restoring")
    armed = False
    try:
        if not saved or not saved.get("windows"):
            set_phase(context, runtime_id, "ready")
            return
        if saved.get("version") != 1:
            raise ctl.ContextError("Unsupported Chromium snapshot version")
        for window in saved["windows"]:
            uuid.UUID(window["id"])
            validate_tabs(window["tabs"])
        import persistence
        names = {m["name"] for m in monitors()}
        if not names:
            raise ctl.ContextError("No monitor available for browser restore")
        connected = endpoint().exists()
        if connected:
            # Reject an old running extension before launching any helper.
            require_quiet_bridge()
        ctl.evaluate("require('context-browser').begin(" + ctl.lua_string(runtime_id) + ")")
        armed = True
        # A narrowly matched hidden helper supplies the first preloaded marker
        # tab, without adding temporary tabs to a visible user window. App startup
        # also avoids Chromium's automatic global pinned-tab restoration.
        ctl.spawn([str(Path.home() / ".nix-profile/bin/chromium"), "--app=" + ORIGIN + "bootstrap.html"])
        deadline = time.monotonic() + 15
        while not endpoint().exists() and time.monotonic() < deadline:
            time.sleep(.1)
        if not connected:
            require_quiet_bridge()
        focused = None
        placements = []
        for slot, window in enumerate(sorted(saved["windows"], key=lambda w: w["order"]), 1):
            handle = request("restore", window=window, route={"runtime": runtime_id, "slot": slot})
            # Native identity must still refer to a live ordinary browser window.
            if not any(c["address"] == handle["address"] and c["pid"] == handle["pid"]
                       and c.get("class", "").lower() in CLASSES for c in ctl.clients()):
                raise ctl.ContextError("Restored Chromium window disappeared")
            target = dict(window, address=handle["address"],
                          monitor=window["monitor"] if window["monitor"] in names else min(names))
            placements.append(target)
            if window.get("focused"):
                focused = handle["address"]
        ctl.evaluate("require('context-browser').commit(" + ctl.lua_string(runtime_id) + ","
                     + persistence.lua_value(placements) + ")")
        # Session ownership publication is debounced after workspace moves. Keep
        # autosave paused until it acknowledges these newly mapped windows.
        addresses = {item["address"] for item in placements}
        deadline = time.monotonic() + 3
        while not addresses.issubset(set(next((s for s in ctl.snapshot()["sessions"] if s["id"] == runtime_id), {}).get("windows", []))):
            if time.monotonic() >= deadline:
                raise ctl.ContextError("Restored Chromium ownership was not published")
            time.sleep(.01)
        view = {}
        for output in saved.get("desktop", []):
            monitor = output["monitor"] if output["monitor"] in names else min(names)
            view.setdefault(monitor, dict(output, monitor=monitor))
        if view:
            ctl.evaluate("require('context-terminals').view(" + ctl.lua_string(runtime_id) + ","
                         + persistence.lua_value(list(view.values())) + ")")
        if focused:
            ctl.evaluate("if require('sessions').state().active == " + ctl.lua_string(runtime_id)
                         + " then require('sessions').focus_window(" + ctl.lua_string("address:" + focused)
                         + ",{preserve_cursor=true}) end")
        set_phase(context, runtime_id, "ready")
    except Exception:
        # Keep original snapshot and pause autosave after partial restore. Retry is
        # idempotent: extension reuses windows by saved logical UUID.
        set_phase(context, runtime_id, "failed")
        raise
    finally:
        if armed:
            try:
                ctl.evaluate("require('context-browser').abort(" + ctl.lua_string(runtime_id) + ")")
            except Exception as exc:
                print(f"context-chromium: restore cleanup: {exc}", file=sys.stderr)


def identify(token, initial=False):
    if not re.fullmatch(r"context-window-[0-9a-f-]{36}", token):
        raise ctl.ContextError("Invalid window identification token")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        matches = [c for c in ctl.clients() if c.get("class", "").lower() in CLASSES
                   and (c.get("title") == token or c.get("title", "").startswith(token + " - "))]
        if len(matches) == 1:
            if initial and (not matches[0].get("initialTitle", "").startswith(token)
                            or matches[0].get("workspace", {}).get("name") != "special:context-browser-restore"):
                raise ctl.ContextError("Chromium restore window did not map on its staging workspace")
            return {"address": matches[0]["address"], "pid": matches[0]["pid"]}
        time.sleep(.05)
    raise ctl.ContextError("Could not identify Chromium's Wayland window")


class NativeHost:
    def __init__(self, source, sink):
        self.source, self.sink = source, sink
        self.output_lock = threading.Lock()
        self.pending_lock = threading.Lock()
        self.pending = {}

    def send(self, value):
        payload = json.dumps(value).encode()
        if len(payload) > MAX_MESSAGE:
            raise ctl.ContextError("Browser message too large")
        with self.output_lock:
            self.sink.write(struct.pack("<I", len(payload)) + payload)
            self.sink.flush()

    def serve_client(self, connection):
        with connection:
            identifier = str(uuid.uuid4())
            event, box = threading.Event(), {}
            try:
                connection.settimeout(45)
                _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != os.getuid():
                    raise ctl.ContextError("Browser requester belongs to another user")
                value = receive_line(connection)
                if value.get("op") not in {"snapshot", "restore", "capabilities"}:
                    raise ctl.ContextError("Unknown browser operation")
                with self.pending_lock:
                    self.pending[identifier] = (event, box)
                self.send(dict(value, id=identifier))
                if not event.wait(40):
                    raise ctl.ContextError("Chromium extension timed out")
                response = box["response"]
            except Exception as exc:
                response = {"error": str(exc)}
            finally:
                with self.pending_lock:
                    self.pending.pop(identifier, None)
            connection.sendall(json.dumps(response).encode() + b"\n")

    def accept(self, server):
        while True:
            connection, _ = server.accept()
            threading.Thread(target=self.serve_client, args=(connection,), daemon=True).start()

    def run(self):
        path = endpoint()
        # Only one shared-profile bridge. A second profile must not displace it.
        with (path.parent / "context-chromium-host.lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            path.unlink(missing_ok=True)
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(str(path))
                path.chmod(0o600)
                server.listen(8)
                threading.Thread(target=self.accept, args=(server,), daemon=True).start()
                try:
                    self.read_messages()
                finally:
                    path.unlink(missing_ok=True)

    def read_messages(self):
        while True:
            header = self.source.read(4)
            if not header:
                return
            if len(header) != 4:
                raise ctl.ContextError("Truncated native message header")
            size, = struct.unpack("<I", header)
            if size > MAX_MESSAGE:
                raise ctl.ContextError("Native browser message too large")
            payload = self.source.read(size)
            if len(payload) != size:
                raise ctl.ContextError("Truncated native message")
            value = json.loads(payload)
            with self.pending_lock:
                waiting = self.pending.get(value.get("id"))
                if waiting:
                    event, box = waiting
                    box["response"] = value
                    event.set()
                    continue
            try:
                if value.get("op") == "identify":
                    self.send({"id": value["id"], "result": identify(value["token"], value.get("initial", False))})
                elif value.get("op") == "arm":
                    runtime, slot, token = value["runtime"], value["slot"], value["token"]
                    if not isinstance(runtime, str) or type(slot) is not int or not isinstance(token, str):
                        raise ctl.ContextError("Invalid browser restore route")
                    ctl.evaluate("require('context-browser').arm(" + ctl.lua_string(runtime) + ","
                                 + str(slot) + "," + ctl.lua_string(token) + ")")
                    self.send({"id": value["id"], "result": None})
                elif value.get("op") == "save":
                    save_windows(value["windows"])
            except Exception as exc:
                print(f"context-chromium: {exc}", file=sys.stderr)
                if value.get("id"):
                    self.send({"id": value["id"], "error": str(exc)})


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--native" and sys.argv[2] == ORIGIN:
        NativeHost(sys.stdin.buffer, sys.stdout.buffer).run()
    else:
        raise ctl.ContextError("Native host requires its registered Chromium extension")


if __name__ == "__main__":
    main()
