#!/usr/bin/env python3
"""Persistent notebooks; compositor sessions remain disposable runtime state."""

import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import repositories

missing_directories = set()
HOME_ID = "cd320198-c774-58ac-a98e-3943ff8d7580"


def home_context():
    """The global notebook is also a workspace; identity never comes from its name."""
    data = read_json(contained(root(), root() / ".context/context.json"), {})
    if not isinstance(data, dict):
        raise ContextError("Invalid Home context settings")
    configured = data.get("working_directory", ".")
    cwd = working_path(root(), configured)
    return {"id": HOME_ID, "name": "Home", "label": "Home", "role": "home",
            "path": str(root()), "cwd": str(cwd), "working_directory": configured,
            "working_directory_path": str(cwd), "working_directory_available": None,
            "work_widget_visible": data.get("work_widget_visible", True) is not False,
            "work_widget_monitors": data.get("work_widget_monitors", {})}


def with_home(contexts):
    return [home_context(), *(item for item in contexts if item["id"] != HOME_ID)]


class ContextError(Exception):
    pass


def root():
    return Path(os.environ.get("CONTEXT_ROOT", str(Path.home() / "sessions"))).absolute()


def state_root():
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "desktop-contexts"


def compositor_live(runtime, value):
    """The compositor writes its pid as the first hyprland.lock line; a dead
    instance leaves the directory and even the socket file behind, so only the
    pid tells whether this signature is still serving."""
    try:
        lock = (Path(runtime) / "hypr" / value / "hyprland.lock").read_text()
        pid = int(lock.split("\n", 1)[0].strip())
        comm = (Path("/proc") / str(pid) / "comm").read_text().strip().lower()
    except (OSError, ValueError):
        return False
    return "hyprland" in comm


def signature():
    value = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "offline")
    if not value or "/" in value or value in (".", ".."):
        raise ContextError("Invalid compositor signature")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime or value == "offline" or compositor_live(runtime, value):
        return value
    # The user manager outlives compositors and keeps the environment of
    # whichever instance imported last, so the inherited signature can point
    # at an instance that already exited. Follow the live compositor instead,
    # preferring the most recently touched one with a runtime snapshot.
    live = []
    try:
        for entry in (Path(runtime) / "hypr").iterdir():
            candidate = entry.name
            if candidate == value or candidate in (".", "..") or "/" in candidate:
                continue
            try:
                stamp = entry.stat().st_mtime_ns
            except OSError:
                continue
            if not compositor_live(runtime, candidate):
                continue
            try:
                snapshot = (Path(runtime) / f"hyprland-sessions-{candidate}.json").exists()
            except OSError:
                snapshot = False
            live.append((snapshot, stamp, candidate))
    except OSError:
        return value
    if not live:
        return value
    live.sort()
    return live[-1][2]


def hyprctl_environment():
    environment = dict(os.environ)
    environment["HYPRLAND_INSTANCE_SIGNATURE"] = signature()
    return environment


def runtime_path(prefix):
    directory = os.environ.get("XDG_RUNTIME_DIR")
    if not directory:
        raise ContextError("XDG_RUNTIME_DIR is required")
    return Path(directory) / f"{prefix}-{signature()}.json"


def read_json(path, default=None):
    try:
        with path.open() as stream:
            return json.load(stream)
    except FileNotFoundError:
        if default is not None:
            return default
        raise ContextError(f"Missing JSON file: {path}") from None
    except (ValueError, OSError) as exc:
        raise ContextError(f"Cannot read {path}: {exc}") from exc


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".contextctl-", delete=False) as stream:
            temporary = stream.name
            json.dump(value, stream, ensure_ascii=True, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def mutation_lock():
    state_root().mkdir(parents=True, exist_ok=True)
    with (state_root() / "contextctl.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


@contextmanager
def runtime_operation(runtime_id):
    state_root().mkdir(parents=True, exist_ok=True)
    key = uuid.uuid5(uuid.NAMESPACE_URL, runtime_id).hex
    with (state_root() / f"close-{key}.lock").open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ContextError("This session is already being restored or saved for closure") from None
        yield


def relative_name(value, leaf=False):
    parts = value.split("/")
    if (not value or value != value.strip() or (leaf and len(parts) != 1)
            or any(not part or part.startswith(".")
                   or any(ord(char) < 32 or ord(char) == 127 for char in part) for part in parts)):
        raise ContextError(f"Invalid context name: {value!r}")
    return Path(*parts)


def contained(base, path):
    if not path.resolve().is_relative_to(base.resolve()):
        raise ContextError(f"Path escapes context: {path}")
    return path


def working_path(directory, value):
    if (not isinstance(value, str) or not value or ".." in value.split("/")
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ContextError(f"Invalid working_directory: {value!r}")
    if Path(value).is_absolute():
        return Path(value)
    return contained(directory, directory / value)


def read_context(directory, check_working_directory=False):
    """Validate one local owner without inspecting any other context or work root."""
    directory = contained(root(), Path(directory).absolute())
    if directory == root():
        item = home_context()
        return check_directory(item) if check_working_directory else item
    relative = directory.relative_to(root()).as_posix()
    relative_name(relative)
    metadata = contained(directory, directory / ".context/context.json")
    data = read_json(metadata)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ContextError(f"Invalid context metadata: {metadata}")
    try:
        identifier = str(uuid.UUID(data["id"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ContextError(f"Invalid context UUID: {metadata}") from None
    if identifier != data["id"] or data.get("name") != directory.name:
        raise ContextError(f"Context metadata/name conflict: {metadata}")
    vault = contained(directory, directory / ".context/notes")
    if not vault.is_dir() or not (vault / ".obsidian").is_dir():
        raise ContextError(f"Incomplete note vault: {vault}")
    cwd = working_path(directory, data.get("working_directory"))
    item = {"id": identifier, "name": relative, "label": relative,
            "path": str(directory), "cwd": str(cwd.absolute()),
            "working_directory": data["working_directory"],
            "working_directory_path": str(cwd.absolute()),
            "working_directory_available": None,
            "work_widget_visible": data.get("work_widget_visible", True) is not False,
            "work_widget_monitors": data.get("work_widget_monitors", {})}
    return check_directory(item) if check_working_directory else item


def check_directory(item):
    item = dict(item)
    cwd = Path(item["working_directory_path"])
    result = []

    def probe():
        try:
            result.append(cwd.is_dir())
        except BaseException as exc:
            result.append(exc)

    # A selected offline mount can also hang in stat(). Bound foreground waiting;
    # daemon probe never holds a mutation lock or delays process exit.
    thread = threading.Thread(target=probe, daemon=True)
    thread.start()
    thread.join(.15)
    available = result[0] if result else None
    if isinstance(available, BaseException):
        raise available
    item["working_directory_available"] = available
    item["cwd"] = str(cwd) if available else item["path"]
    if not available and cwd not in missing_directories:
        print(f"contextctl: Missing working directory {cwd}; using {item['path']}; notebook remains available", file=sys.stderr)
        missing_directories.add(cwd)
    elif available:
        missing_directories.discard(cwd)
    return item


def index_path():
    # Root-specific, machine-local; never sync absolute paths between devices.
    key = uuid.uuid5(uuid.NAMESPACE_URL, str(root())).hex
    return state_root() / f"index-{key}.json"


def index_stamp():
    try:
        stat = index_path().stat()
        return stat.st_ino, stat.st_mtime_ns
    except FileNotFoundError:
        return None


def remember_contexts(contexts, replace=False, expected_stamp=None):
    contexts = [item for item in contexts if item["id"] != HOME_ID]
    state_root().mkdir(parents=True, exist_ok=True)
    with index_path().with_suffix(".lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        # Discovery may overlap a foreground create/rename. Never publish its
        # older snapshot over a newer owner registration.
        if replace and index_stamp() != expected_stamp:
            return
        _remember_contexts(contexts, replace)


def _remember_contexts(contexts, replace):
    path = index_path()
    previous = read_json(path, {})
    entries = {} if replace else previous.get("paths", {})
    metadata = {} if replace else previous.get("contexts", {})
    entries.update({item["id"]: item["path"] for item in contexts})
    metadata.update({item["id"]: item for item in contexts})
    value = {"paths": entries, "contexts": metadata}
    if read_json(path, {}) != value:
        atomic_json(path, value)


def known_contexts():
    """Cached discovery metadata for hierarchy calculations, not launch authority."""
    value = read_json(index_path(), {})
    return with_home(list(value["contexts"].values()) if "contexts" in value else scan(check_working_directories=False))


def scan(check_working_directories=True):
    previous_index = index_stamp()
    contexts = []
    seen = set()
    checkouts = set()
    if not root().exists():
        return contexts
    for directory, children, _ in os.walk(root(), followlinks=False):
        directory = Path(directory)
        # The sessions root owns the explicit global notebook, not a saved
        # context. Its hidden metadata must not be parsed as context.json.
        if ".context" in children and directory != root():
            relative = directory.relative_to(root()).as_posix()
            relative_name(relative)
            metadata = contained(directory, directory / ".context/context.json")
            data = read_json(metadata)
            try:
                paths = repositories.repository_paths(directory, data)
                checkouts.update(path for checkout in paths for path in (checkout, checkout.resolve()))
            except repositories.RepositoryError as exc:
                raise ContextError(str(exc)) from exc
            if not isinstance(data, dict) or data.get("version") != 1:
                raise ContextError(f"Invalid context metadata: {metadata}")
            try:
                identifier = str(uuid.UUID(data["id"]))
            except (KeyError, ValueError, TypeError, AttributeError):
                raise ContextError(f"Invalid context UUID: {metadata}") from None
            if identifier != data["id"] or data.get("name") != directory.name:
                raise ContextError(f"Context metadata/name conflict: {metadata}")
            if identifier in seen:
                raise ContextError(f"Duplicate context ID: {identifier}")
            if identifier == HOME_ID:
                raise ContextError("Context UUID conflicts with the global root identity")
            seen.add(identifier)
            vault = contained(directory, directory / ".context/notes")
            if not vault.is_dir() or not (vault / ".obsidian").is_dir():
                raise ContextError(f"Incomplete note vault: {vault}")
            cwd = working_path(directory, data.get("working_directory"))
            configured_cwd = cwd
            # Metadata consumers must not stat external roots: an offline SMB
            # share can block a harmless context listing for several minutes.
            available = cwd.is_dir() if check_working_directories else None
            if available is False:
                if cwd not in missing_directories:
                    print(f"contextctl: Missing working directory {cwd}; using {directory}; notebook remains available", file=sys.stderr)
                    missing_directories.add(cwd)
                cwd = directory
            else:
                missing_directories.discard(cwd)
            contexts.append({"id": identifier, "name": relative, "label": relative,
                             "path": str(directory.absolute()), "cwd": str(cwd.absolute()),
                             "working_directory": data["working_directory"],
                             "working_directory_path": str(configured_cwd.absolute()),
                             "working_directory_available": available,
                             "work_widget_visible": data.get("work_widget_visible", True) is not False,
                             "work_widget_monitors": data.get("work_widget_monitors", {})})
        children[:] = sorted(child for child in children if not child.startswith(".")
                             and directory / child not in checkouts and not (directory / child).is_symlink())
    contexts = sorted(contexts, key=lambda item: item["name"])
    remember_contexts(contexts, replace=True, expected_stamp=previous_index)
    return contexts


def local_state():
    value = read_json(state_root() / f"{signature()}.json", {"mappings": {}, "last_active": None})
    if (not isinstance(value, dict) or not isinstance(value.get("mappings"), dict)
            or any(not isinstance(key, str) or not isinstance(item, str) for key, item in value["mappings"].items())
            or len(set(value["mappings"].values())) != len(value["mappings"])):
        raise ContextError("Invalid local runtime mappings")
    home = next((item for item in snapshot()["sessions"] if item.get("role") == "home"), None)
    if home:
        if any(key != HOME_ID and runtime == home["id"] for key, runtime in value["mappings"].items()):
            raise ContextError("Home runtime is mapped to another context")
        value["mappings"][HOME_ID] = home["id"]
    else:
        value["mappings"].pop(HOME_ID, None)
    return value


def save_state(value):
    atomic_json(state_root() / f"{signature()}.json", value)


def snapshot():
    value = read_json(runtime_path("hyprland-sessions"), {"sessions": [], "active": None})
    if not isinstance(value, dict) or not isinstance(value.get("sessions"), list):
        raise ContextError("Invalid runtime snapshot")
    ids = set()
    for item in value["sessions"]:
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not isinstance(item.get("name"), str) or item["id"] in ids):
            raise ContextError("Invalid runtime session")
        ids.add(item["id"])
    if sum(item.get("role") == "home" for item in value["sessions"]) > 1:
        raise ContextError("Runtime snapshot contains multiple Home roots")
    return value


def catalog(contexts=None):
    contexts, local, live = with_home([dict(item) for item in contexts] if contexts is not None
                                    else scan(check_working_directories=False)), local_state(), snapshot()
    sessions = {item["id"]: item for item in live["sessions"]}
    active = None
    for item in contexts:
        runtime_id = local["mappings"].get(item["id"])
        session = sessions.get(runtime_id)
        item.update(runtime_id=runtime_id if session else None,
                    window_count=session.get("window_count", 0) if session else 0,
                    closing=bool(session.get("closing", False)) if session else False)
        if session and runtime_id == live.get("active"):
            active = item["id"]
    import organization
    return {"contexts": contexts, "active_context": active, "home_id": HOME_ID,
            "nodes": organization.resolve(contexts), "can_undo": organization.can_undo()}


def publish(record_activation=False, contexts=None):
    value = catalog(contexts)
    path = runtime_path("desktop-contexts")
    if read_json(path, {}) != value:
        atomic_json(path, value)
    if record_activation:
        local = local_state()
        if local.get("last_active") != value["active_context"]:
            local["last_active"] = value["active_context"]
            save_state(local)
    return value


def find_context(identifier):
    item = selected_context(identifier)
    if item is not None:
        return check_directory(item)
    raise ContextError(f"Unknown context: {identifier}")


def set_working_directory(identifier, value):
    """Caller holds mutation_lock; update configuration without moving live panes."""
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    directory = Path(item["path"])
    working_path(directory, value)
    metadata = contained(directory, directory / ".context/context.json")
    data = read_json(metadata, {}) if identifier == HOME_ID else read_json(metadata)
    data["working_directory"] = value
    atomic_json(metadata, data)
    remember_contexts([read_context(directory)])


def toggle_work_widget(identifier, monitor=None):
    """Caller holds mutation_lock; preserve unrelated context metadata."""
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    directory = Path(item["path"])
    metadata = contained(directory, directory / ".context/context.json")
    data = read_json(metadata, {}) if identifier == HOME_ID else read_json(metadata)
    if monitor is not None:
        if not monitor.strip():
            raise ContextError("Monitor name must not be empty")
        monitors = dict(data.get("work_widget_monitors", {}))
        monitors[monitor] = monitors.get(monitor, data.get("work_widget_visible", True)) is False
        data["work_widget_monitors"] = monitors
    else:
        data["work_widget_visible"] = data.get("work_widget_visible", True) is False
    atomic_json(metadata, data)
    remember_contexts([read_context(directory)])


def create(name, working_directory=".", locked=False):
    """Create without launching applications. Safe for migration callers."""
    with nullcontext() if locked else mutation_lock():
        scan(check_working_directories=False)  # Never mutate a conflicted synced tree.
        directory = contained(root(), root() / relative_name(name))
        if any(directory.resolve().is_relative_to(item["path"].resolve()) for item in repositories.registered(root())):
            raise ContextError("Contexts cannot be created inside a registered Git checkout")
        working_path(directory, working_directory)
        metadata = directory / ".context/context.json"
        if metadata.exists() or (directory / ".context").exists():
            raise ContextError(f"Context already exists or is incomplete: {name}")
        notes = contained(directory, directory / ".context/notes")
        notes.mkdir(parents=True, exist_ok=True)
        (notes / ".obsidian").mkdir(exist_ok=True)
        for filename, value in (("app.json", {}), ("appearance.json", {})):
            path = notes / ".obsidian" / filename
            if not path.exists():
                atomic_json(path, value)
        import notebook
        notebook.setup(notes)
        data = {"version": 1, "id": str(uuid.uuid4()), "name": directory.name,
                "working_directory": working_directory, "repositories": []}
        atomic_json(metadata, data)
        remember_contexts([read_context(directory)])
        return data


def lua_string(value):
    # Decimal byte escapes are Lua-compatible, unlike JSON's Unicode escapes.
    return '"' + "".join(f"\\{byte:03d}" for byte in value.encode("utf-8")) + '"'


def evaluate(statement):
    result = subprocess.run(["hyprctl", "eval", statement], capture_output=True, text=True, timeout=3,
                            env=hyprctl_environment())
    output = result.stdout.strip()
    if result.returncode or output != "ok" or result.stderr.strip():
        raise ContextError(f"hyprctl eval failed: {output} {result.stderr.strip()}")


def clients():
    result = subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True, timeout=3,
                            env=hyprctl_environment())
    if result.returncode:
        raise ContextError("Cannot inspect existing note windows")
    value = json.loads(result.stdout)
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ContextError("Invalid client snapshot")
    return value


def process_profile(pid):
    if type(pid) is not int or pid <= 0:
        return None
    try:
        arguments = (Path("/proc") / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return None  # The process may have exited, or procfs may deny access.
    profiles = [os.fsdecode(argument[len(b"--user-data-dir="):]) for argument in arguments
                if argument.startswith(b"--user-data-dir=")]
    # Electron rewrites argv into one process-title string after startup.
    if not profiles and len([argument for argument in arguments if argument]) == 1:
        title = os.fsdecode(arguments[0])
        match = re.search(r"(?:^| )--class=context-notes-([0-9a-f-]{36})(?: |$)", title)
        if match:
            profile = str(state_root() / "obsidian" / match[1])
            if f" --user-data-dir={profile} --class=context-notes-{match[1]}" in title:
                profiles = [profile]
    return profiles[0] if len(profiles) == 1 else None


def note_context(client, contexts):
    # Native Wayland may ignore --class; the main PID retains its profile argument.
    profile = process_profile(client.get("pid"))
    for item in contexts:
        if profile == str(state_root() / "obsidian" / item["id"]):
            return item
    return next((item for item in contexts
                 if client.get("class") == f"context-notes-{item['id']}"), None)


def route_note(client, item):
    runtime_id = item.get("runtime_id")
    if (not runtime_id or local_state()["mappings"].get(item["id"]) != runtime_id
            or not any(entry["id"] == runtime_id for entry in snapshot()["sessions"])):
        return
    workspace = f"special:session-{runtime_id}-notes"
    current = client.get("workspace") or {}
    if (current.get("address") or current.get("name")) == workspace:
        return
    address = client.get("address")
    if not isinstance(address, str) or not address:
        raise ContextError("Existing note window has no address")
    evaluate("local r=hl.dispatch(hl.dsp.window.move({window="
             + lua_string("address:" + address) + ",workspace="
             + lua_string(workspace) + ",follow=false})); assert(r.ok, r.error)")


def reconcile_notes(contexts):
    live = [item for item in contexts if item["runtime_id"]]
    if not live:
        return
    for client in clients():
        item = note_context(client, live)
        if item is not None:
            route_note(client, item)


def open_context(identifier, background=False):
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    # External availability checks must not hold the global mutation lock.
    item = check_directory(item)
    with mutation_lock():
        item, runtime_id, created = prepare_open(identifier, item)
    finish_open(item, runtime_id, created, background)


def finish_open(item, runtime_id, created, background):
    import persistence
    # Lifecycle bookkeeping uses only the short publication lock. Application
    # startup must never run while holding the global catalog/launcher lock.
    persistence.set_lifecycle(item, "open")
    if created:
        if background:
            spawn([sys.executable, "-B", str(Path(__file__).absolute()), "restore-runtime", item["id"], runtime_id])
        else:
            restore_context(item["id"], runtime_id)


def move_window(identifier, address):
    if not re.fullmatch(r"0x[0-9a-fA-F]+", address):
        raise ContextError("Invalid window address")
    if not any(client.get("address") == address for client in clients()):
        raise ContextError("Window no longer exists")
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    item = check_directory(item)
    with mutation_lock():
        item, runtime_id, created = prepare_open(identifier, item)
    # Restorers apply saved views/focus. Transfer last so they cannot undo follow.
    # Application startup must not hold the global mutation lock.
    finish_open(item, runtime_id, created, background=False)
    with mutation_lock():
        evaluate("require('sessions').move_window_to_session("
                 + lua_string(runtime_id) + "," + lua_string("address:" + address) + ")")


def restore_context(identifier, runtime_id):
    import persistence
    with runtime_operation(runtime_id):
        with mutation_lock():
            item = launch_context(runtime_id, metadata_only=True, check_working_directory=False)
            if item is None or item["id"] != identifier:
                raise ContextError("Context/runtime mapping changed before restoration")
        persistence.restore(check_directory(item), runtime_id)
        import context_chromium
        context_chromium.restore(item, runtime_id)


def prepare_open(identifier, item=None):
    """Create/switch runtime and save mapping; caller holds mutation_lock."""
    item = item or selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    local, live = local_state(), snapshot()
    runtime_id = local["mappings"].get(identifier)
    session = next((entry for entry in live["sessions"] if entry["id"] == runtime_id), None)
    if session:
        evaluate(f"require('sessions').switch({lua_string(runtime_id)})")
        return item, runtime_id, False
    is_home = identifier == HOME_ID
    if not is_home and any(entry["name"] == item["name"] and entry.get("role") != "home" for entry in live["sessions"]):
        raise ContextError(f"Unmapped runtime session already named {item['name']!r}; refusing to claim it")
    evaluate("require('sessions').home()" if is_home else f"require('sessions').create({lua_string(item['name'])})")
    deadline = time.monotonic() + 2
    while True:
        matches = [entry for entry in snapshot()["sessions"]
                   if (entry.get("role") == "home" if is_home else
                       entry["name"] == item["name"] and entry.get("role") != "home")]
        if len(matches) == 1:
            runtime_id = matches[0]["id"]
            break
        if len(matches) > 1 or time.monotonic() >= deadline:
            raise ContextError("Created runtime session not uniquely visible in snapshot")
        time.sleep(0.05)
    if runtime_id in {value for key, value in local["mappings"].items() if key != identifier}:
        raise ContextError("Created runtime ID is already mapped to another context")
    local["mappings"][identifier] = runtime_id
    save_state(local)
    if snapshot().get("active") != runtime_id:
        raise ContextError("Active runtime changed before restoration; mapping saved")
    return item, runtime_id, True


def rename_context(identifier, new_name):
    if identifier == HOME_ID:
        raise ContextError("Home is the global root, not a movable context directory")
    relative_name(new_name, leaf=True)
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Unknown context: {identifier}")
    directory = Path(item["path"])
    affected = [entry for entry in catalog()["contexts"]
                if Path(entry["path"]).is_relative_to(directory)]
    if any(read_json(Path(entry["path"]) / ".context/context.json").get("repositories")
           for entry in affected):
        raise ContextError("Repository contexts cannot be renamed yet; Git sync paths and compatibility links must change together")
    if any(entry["runtime_id"] for entry in affected):
        raise ContextError("Close context and descendant runtime sessions before renaming")
    if any(note_context(client, affected) is not None for client in clients()):
        raise ContextError("Close note vault windows before renaming")
    target = contained(root(), directory.with_name(new_name))
    if target.exists():
        raise ContextError(f"Destination already exists: {target}")
    data = read_json(directory / ".context/context.json")
    directory.rename(target)
    data["name"] = new_name
    try:
        atomic_json(target / ".context/context.json", data)
    except OSError:
        target.rename(directory)
        raise
    remember_contexts([read_context(target / Path(entry["path"]).relative_to(directory)) for entry in affected])


def selected_context(identifier):
    if identifier == HOME_ID:
        return home_context()
    # The published catalog is a local UUID -> directory index, not launch-time
    # authority for settings. Read only the selected context's current metadata.
    index = read_json(index_path(), {})
    directory = index.get("paths", {}).get(identifier)
    if not directory and os.environ.get("CONTEXT_ID") == identifier:
        candidate = os.environ.get("CONTEXT_DIRECTORY")
        if candidate and Path(candidate).absolute().is_relative_to(root()):
            directory = candidate
    if directory:
        try:
            item = read_context(directory)
        except ContextError:
            raise ContextError(f"Context {identifier} is unavailable; wait for catalog reconciliation") from None
        if item["id"] != identifier:
            raise ContextError("Context path changed ownership; wait for catalog reconciliation")
        return item
    # One cold discovery before the watcher has built the local index. Once it
    # exists, misses/stale paths never trigger a foreground tree walk.
    if not index:
        return next((item for item in scan(check_working_directories=False)
                     if item["id"] == identifier), None)
    return None


def launch_context(runtime_id=None, metadata_only=False, check_working_directory=True):
    live = snapshot()
    runtime_id = runtime_id or live.get("active")
    if runtime_id is not None and not any(entry["id"] == runtime_id for entry in live["sessions"]):
        raise ContextError(f"Runtime session has closed: {runtime_id}")
    identifier = next((key for key, value in local_state()["mappings"].items()
                       if value == runtime_id), None)
    if identifier is None:
        return None
    item = selected_context(identifier)
    if item is None:
        raise ContextError(f"Mapped context is unavailable: {identifier}")
    item["runtime_id"] = runtime_id
    return check_directory(item) if check_working_directory else item


def spawn(arguments, *, env=None):
    subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=env)


def obsidian_environment(identifier):
    """Give each profile its own Obsidian CLI socket, preserving Wayland access."""
    environment = os.environ.copy()
    runtime = Path(environment.get("XDG_RUNTIME_DIR", f"/tmp/runtime-{os.getuid()}"))
    # Obsidian 1.14.5 unlinks/rebinds .obsidian-cli.sock even with a separate
    # --user-data-dir. Keep paths short enough for Unix domain sockets.
    key = hashlib.sha256(identifier.encode()).hexdigest()[:16]
    directory = runtime / f"obsidian-{key}"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    display = environment.get("WAYLAND_DISPLAY")
    if display and not Path(display).is_absolute():
        environment["WAYLAND_DISPLAY"] = str(runtime / display)
    environment["XDG_RUNTIME_DIR"] = str(directory)
    return environment


def notes(runtime_id=None, global_notebook=False):
    if global_notebook:
        import notebook_hierarchy
        reconcile_notebooks()
        item = {"id": notebook_hierarchy.GLOBAL_ID, "path": str(root())}
    else:
        item = launch_context(runtime_id, metadata_only=True, check_working_directory=False)
    if item is None:
        # Runtime-only sessions retain the original general-notebook shortcut.
        spawn(["obsidian"])
        return
    vault = contained(Path(item["path"]), Path(item["path"]) / ".context/notes")
    if not vault.is_dir():
        raise ContextError(f"Incomplete note vault: {vault}")
    import notebook
    notebook.setup(vault)
    window_class = f"context-notes-{item['id']}"
    for client in clients():
        if note_context(client, [item]) is not None:
            if global_notebook:
                spawn(["obsidian", f"--user-data-dir={state_root() / 'obsidian' / item['id']}",
                       f"--class={window_class}"], env=obsidian_environment(item["id"]))
            else:
                route_note(client, item)
            return
    profile = state_root() / "obsidian" / item["id"]
    config_path = profile / "obsidian.json"
    config = read_json(config_path, {})
    if not isinstance(config, dict) or not isinstance(config.get("vaults", {}), dict):
        raise ContextError(f"Invalid Obsidian profile: {config_path}")
    vaults = config.setdefault("vaults", {})
    vault_id = item["id"].replace("-", "")[:16]
    registration = vaults.setdefault(vault_id, {})
    if not isinstance(registration, dict):
        raise ContextError(f"Invalid vault registration: {config_path}")
    registration.update(path=str(vault), ts=int(time.time() * 1000), open=True)
    atomic_json(config_path, config)
    vault_state = profile / f"{vault_id}.json"
    if not vault_state.exists():
        atomic_json(vault_state, {})
    notebook.enable_profile(profile, vault_id)
    spawn(["obsidian", f"--user-data-dir={profile}", f"--class={window_class}"],
          env=obsidian_environment(item["id"]))


def terminal(runtime_id=None):
    item = launch_context(runtime_id, metadata_only=True)
    cwd = item["cwd"] if item else str(Path.home())
    if item:
        name = f"context-{item['id']}"
    else:
        runtime_id = runtime_id or snapshot().get("active")
        if not runtime_id:
            raise ContextError("No active runtime for terminal")
        name = f"desktop-{signature()}-{runtime_id}"
        # tmux treats periods and colons as target separators.
        name = name.replace(".", "_").replace(":", "_")
    arguments = ["kitty", "--directory", cwd, "--hold"]
    if item:
        arguments += ["env", f"CONTEXT_DIRECTORY={item['path']}", f"CONTEXT_ID={item['id']}"]
    spawn([*arguments, "create-tmux-session", cwd, name, "--attach"])


def close_kitty_windows(runtime_id):
    """Close only this runtime's Kitty OS windows, without interactive prompts.

    A shared Kitty process can host OS windows in several desktop contexts. Only
    use the socket when Kitty reports exactly one OS window and the compositor
    agrees; ambiguous instances and older processes keep normal close handling.
    """
    runtime = next((s for s in snapshot()["sessions"] if s["id"] == runtime_id), {})
    addresses = set(runtime.get("windows", []))
    if not addresses:
        return []
    windows = clients()
    handled = []
    for window in windows:
        address, pid = window.get("address"), window.get("pid")
        if address not in addresses or type(pid) is not int or pid <= 0:
            continue
        cls = window.get("initialClass") or window.get("class", "")
        if not cls.lower().startswith(("kitty", "context-terminal-")):
            continue
        if sum(w.get("pid") == pid for w in windows) != 1:
            continue
        endpoint = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / f"kitty-context-{pid}"
        if not endpoint.is_socket():
            continue
        command = ["kitty", "@", "--to", f"unix:{endpoint}", "--use-password", "never"]
        try:
            result = subprocess.run([*command, "ls"], capture_output=True, text=True, timeout=3)
            if result.returncode:
                continue
            tree = json.loads(result.stdout)
            if not isinstance(tree, list) or len(tree) != 1:
                continue
            ids = [w["id"] for tab in tree[0]["tabs"] for w in tab["windows"]]
            if not ids or any(type(identifier) is not int or identifier <= 0 for identifier in ids):
                continue
            match = " or ".join(f"id:{identifier}" for identifier in ids)
            result = subprocess.run([*command, "close-window", "--match", match],
                                    capture_output=True, text=True, timeout=3)
            if result.returncode == 0:
                handled.append(address)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            # No force-kill fallback. Normal compositor closure remains available.
            continue
    return handled


def close_context(runtime_id):
    import persistence
    # Serialize retries for this runtime, not every context command. Capturing
    # applications may take seconds and must not block the catalog or launchers.
    with runtime_operation(runtime_id):
        with mutation_lock():
            item = launch_context(runtime_id, metadata_only=True, check_working_directory=False)
        # Barrier still completes before compositor receives any close request.
        if item:
            persistence.checkpoint("close", item["id"])
        else:
            persistence.checkpoint("close", runtime_id=runtime_id)
        with mutation_lock():
            # Runtime IDs are never reused. Do not close another session if the
            # original disappeared while its applications were being captured.
            current = launch_context(runtime_id, metadata_only=True, check_working_directory=False)
            if (current or {}).get("id") != (item or {}).get("id"):
                raise ContextError("Context/runtime mapping changed during checkpoint")
        handled = close_kitty_windows(runtime_id)
        persistence.set_lifecycle(item, "closed" if item else "open")
        addresses = "{" + ",".join("[" + lua_string(address) + "]=true" for address in handled) + "}"
        evaluate("require('context-terminals').close_checkpointed(" + lua_string(runtime_id) + "," + addresses + ")")


def watch():
    previous_stamp = object()
    next_scan = 0
    contexts = []
    previous_scopes = None
    previous_index = None
    previous_notebooks = None
    while True:
        try:
            # Stamp with the resolved signature so following a live compositor
            # after the inherited one died republishes immediately.
            instance = signature()
            try:
                stamp = (instance, runtime_path("hyprland-sessions").stat().st_mtime_ns)
            except FileNotFoundError:
                stamp = (instance, None)
            # Discovery is metadata-only and never holds the foreground lock.
            discovery_changed = index_stamp() != previous_index
            discovery_due = time.monotonic() >= next_scan
            if stamp != previous_stamp or discovery_changed or discovery_due:
                previous_stamp = stamp
                if discovery_changed or time.monotonic() >= next_scan:
                    contexts = scan(check_working_directories=False)
                    next_scan = time.monotonic() + 10
                    previous_index = index_stamp()
                with mutation_lock():
                    value = publish(record_activation=True, contexts=contexts)
                notebook_stamp = [(node["id"], node["path"], node["label"], node["parent_id"])
                                  for node in value["nodes"]]
                if notebook_stamp != previous_notebooks or discovery_changed or discovery_due:
                    reconcile_notebooks()
                    previous_notebooks = notebook_stamp
                import context_chat_library
                scope_stamp = [(item["id"], item["path"], item["working_directory_path"]) for item in contexts], organization_stamp()
                if scope_stamp != previous_scopes:
                    if context_chat_library.refresh_scopes(value["contexts"]):
                        previous_scopes = scope_stamp
                reconcile_notes(value["contexts"])
        except (ContextError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
            print(f"contextctl: {exc}", file=sys.stderr)
        time.sleep(0.2)


def organization_stamp():
    import organization
    return organization.load()


def reconcile_notebooks():
    import notebook_hierarchy
    import organization
    # Separate from foreground catalog publication and its global mutation lock.
    # Serialize simultaneous CLI/watcher reconciliation using a dedicated lock.
    state_root().mkdir(parents=True, exist_ok=True)
    with (state_root() / "notebook-hierarchy.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        # Re-read hierarchy after acquiring the lock, avoiding an older watcher
        # snapshot restoring links removed by a more recent organizer command.
        nodes = organization.resolve(known_contexts())
        errors = notebook_hierarchy.reconcile(nodes)
    for error in errors:
        print(f"contextctl: notebook hierarchy: {error}", file=sys.stderr)
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    command = commands.add_parser("create")
    command.add_argument("name")
    command.add_argument("--open", action="store_true")
    command.add_argument("--background", action="store_true", help="Restore applications in a detached worker")
    command = commands.add_parser("open")
    command.add_argument("id")
    command.add_argument("--background", action="store_true", help="Restore applications in a detached worker")
    command = commands.add_parser("restore-runtime", help=argparse.SUPPRESS)
    command.add_argument("id")
    command.add_argument("runtime")
    command = commands.add_parser("move-window")
    command.add_argument("id")
    command.add_argument("address")
    command = commands.add_parser("rename")
    command.add_argument("id")
    command.add_argument("name")
    command = commands.add_parser("set-working-directory")
    command.add_argument("id")
    command.add_argument("path")
    command = commands.add_parser("toggle-work-widget")
    command.add_argument("id")
    command.add_argument("--monitor")
    command = commands.add_parser("close")
    command.add_argument("--runtime", required=True)
    for name in ("notes", "terminal", "files"):
        command = commands.add_parser(name)
        if name == "notes":
            target = command.add_mutually_exclusive_group()
            target.add_argument("--runtime")
            target.add_argument("--global", dest="global_notebook", action="store_true",
                                help="Open the global notebook with every context nested beneath it")
        else:
            command.add_argument("--runtime")
        if name == "files":
            command.add_argument("--session-directory", action="store_true",
                                 help="Open the session directory instead of its working directory")
    commands.add_parser("watch")
    commands.add_parser("setup-notebooks")
    command = commands.add_parser("organize")
    actions = command.add_subparsers(dest="action", required=True)
    action = actions.add_parser("create")
    action.add_argument("name")
    action.add_argument("--parent")
    action = actions.add_parser("rename")
    action.add_argument("id")
    action.add_argument("name")
    action = actions.add_parser("move")
    action.add_argument("ids", nargs="+")
    action.add_argument("--parent")
    action = actions.add_parser("promote")
    action.add_argument("id")
    action = actions.add_parser("delete")
    action.add_argument("ids", nargs="+")
    action.add_argument("--confirm", action="store_true", required=True)
    actions.add_parser("undo")
    args = parser.parse_args(argv)
    try:
        if args.command == "watch":
            watch()
            return 0
        if args.command == "setup-notebooks":
            import notebook
            with mutation_lock():
                for item in scan(check_working_directories=False):
                    print(json.dumps(notebook.setup(Path(item["path"]) / ".context/notes", force=True)))
            reconcile_notebooks()
            return 0
        if args.command == "close":
            close_context(args.runtime)
            print("ok")
            return 0
        if args.command == "terminal":
            terminal(args.runtime)
            print("ok")
            return 0
        if args.command in ("notes", "files"):
            if args.command == "notes":
                if args.global_notebook:
                    notes(global_notebook=True)
                else:
                    notes(args.runtime)
            else:
                item = launch_context(args.runtime, metadata_only=True,
                                      check_working_directory=not args.session_directory)
                directory = item["path" if args.session_directory else "cwd"] if item else str(Path.home())
                # The compositor/context launcher can retain an old generation
                # in PATH after a rebuild. Resolve the current profile at launch.
                spawn([str(Path.home() / ".nix-profile/bin/strata"), directory])
            print("ok")
            return 0
        if args.command == "open":
            open_context(args.id, background=args.background)
            print("ok")
            return 0
        if args.command == "move-window":
            move_window(args.id, args.address)
            print("ok")
            return 0
        if args.command == "restore-runtime":
            restore_context(args.id, args.runtime)
            print("ok")
            return 0
        if args.command == "organize":
            import organization
            with mutation_lock():
                if args.action == "create":
                    identifier = organization.create(args.name, args.parent)
                elif args.action == "promote":
                    identifier = organization.promote(args.id)
                elif args.action == "rename":
                    organization.change([args.id], new_label=args.name)
                elif args.action == "move":
                    organization.change(args.ids, parent=args.parent)
                elif args.action == "delete":
                    organization.trash_contexts(args.ids)
                else:
                    organization.undo()
                publish()
            reconcile_notebooks()
            print(json.dumps({"id": identifier}) if args.action in ("create", "promote") else "ok")
            return 0
        if args.command == "create":
            data = create(args.name)
            if args.open:
                open_context(data["id"], background=args.background)
            else:
                with mutation_lock():
                    publish()
        else:
            with mutation_lock():
                if args.command == "list":
                    print(json.dumps(publish()))
                    return 0
                if args.command == "rename":
                    rename_context(args.id, args.name)
                elif args.command == "set-working-directory":
                    set_working_directory(args.id, args.path)
                elif args.command == "toggle-work-widget":
                    toggle_work_widget(args.id, args.monitor)
                publish()
        if args.command in ("create", "rename"):
            reconcile_notebooks()
        print("ok")
        return 0
    except (ContextError, repositories.RepositoryError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"contextctl: {exc}", file=sys.stderr)
        if args.command == "restore-runtime":
            import persistence
            persistence.notify([f"Context restoration: {exc}"])
        return 1


if __name__ == "__main__":
    # Persistence imports this module for lifecycle primitives. Keep one class
    # identity when entered through the executable as well as through imports.
    sys.modules["contextctl"] = sys.modules[__name__]
    sys.exit(main())
