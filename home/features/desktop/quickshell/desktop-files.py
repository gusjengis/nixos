"""Small filesystem boundary for the context desktop. Paths are never shell code."""

import argparse
import configparser
import json
import mimetypes
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from urllib.parse import unquote, urlsplit


def entries(directory):
    result = []
    theme = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "icons/MacOS-Native/128x128"
    for path in directory.iterdir():
        if path.name.startswith("."):
            continue
        try:
            folder = path.is_dir()
            stat = path.stat()
        except OSError:
            folder, stat = False, None  # Broken links still belong on the desktop.
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        icon = "folder" if folder else mime.replace("/", "-")
        display_name = path.name
        app_icon = ""
        if not folder and path.suffix == ".desktop":
            entry = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                entry.read(path, encoding="utf-8")
                display_name = entry.get("Desktop Entry", "Name", fallback=path.name)
                app_icon = entry.get("Desktop Entry", "Icon", fallback="")
            except (OSError, UnicodeError, configparser.Error):
                pass
        image = theme / ("places" if folder else "mimetypes") / (icon + ".png")
        if app_icon and "/" not in app_icon:
            app_image = theme / "apps" / (app_icon.removesuffix(".png") + ".png")
            if app_image.is_file():
                image = app_image
        if not image.is_file():
            image = theme / "mimetypes/application-octet-stream.png"
        result.append({"name": path.name, "displayName": display_name, "url": path.as_uri(), "folder": folder,
                       "icon": icon, "iconUrl": image.as_uri() if image.is_file() else "",
                       "modified": stat.st_mtime if stat else 0,
                       "size": stat.st_size if stat else 0})
    return sorted(result, key=lambda entry: entry["name"].casefold())


def new_folder(directory):
    for number in range(1, 10001):
        path = directory / ("untitled folder" if number == 1 else f"untitled folder {number}")
        try:
            path.mkdir()
            return path.name
        except FileExistsError:
            continue
    raise ValueError("Too many untitled folders")


def child(directory, name):
    # Keep mutations at the desktop root; do not resolve symlinks before trashing.
    if not name or name.startswith(".") or Path(name).name != name or "\x00" in name:
        raise ValueError("Expected a visible desktop filename")
    return directory / name


def local_file(url):
    value = urlsplit(url)
    if (value.scheme != "file" or value.netloc not in ("", "localhost")
            or value.query or value.fragment):
        raise ValueError("Only local file drops are supported")
    path = Path(unquote(value.path, errors="strict"))
    if not path.is_absolute() or "\x00" in str(path) or path.name in ("", ".", ".."):
        raise ValueError("Invalid dropped file URL")
    return path


def copy_file(source, destination):
    # Exclusive creation protects files that appear after the preflight check.
    source, destination = Path(source), Path(destination)
    if not stat.S_ISREG(source.stat().st_mode):
        raise OSError(f"Cannot copy special file {source}")
    with source.open("rb") as incoming, destination.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)
    shutil.copystat(source, destination)


def transfer(directory, urls, operation):
    plans = []
    destinations = set()
    for url in urls:
        source = local_file(url)
        mode = source.lstat().st_mode  # Broken symlinks are valid files to transfer.
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
            raise ValueError("Only files, folders, and symlinks can be dropped")
        destination = directory / source.name
        if source.parent.resolve() == directory.resolve():
            continue  # Dropping an existing desktop item is a no-op.
        if source.is_dir() and not source.is_symlink() and source.resolve() in (directory.resolve(), *directory.resolve().parents):
            raise ValueError("Cannot drop a folder into itself")
        if destination in destinations or os.path.lexists(destination):
            raise ValueError(f"A desktop item named {source.name!r} already exists; nothing was replaced")
        destinations.add(destination)
        plans.append((source, destination))
    # Validate the entire drop before moving anything.
    for source, destination in plans:
        if operation == "move":
            # GIO supports cross-filesystem moves. -i with closed stdin refuses
            # overwrite even if another process creates the target mid-transfer.
            subprocess.run(["gio", "move", "-T", "-i", "--", str(source), str(destination)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
            if os.path.lexists(source):
                raise ValueError(f"Could not move {source.name!r}; source was kept")
        elif source.is_symlink():
            destination.symlink_to(os.readlink(source))
        elif source.is_dir():
            shutil.copytree(source, destination, symlinks=True, copy_function=copy_file)
        else:
            copy_file(source, destination)
    return [destination.name for _, destination in plans]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "new-folder", "open", "trash", "move", "copy"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    directory = args.directory.absolute()
    if not directory.is_dir():
        raise ValueError("Context folder unavailable")
    if args.action == "list":
        print(json.dumps(entries(directory)))
    elif args.action == "new-folder":
        print(json.dumps({"created": new_folder(directory)}))
    elif args.action in ("move", "copy"):
        print(json.dumps({"transferred": transfer(directory, args.names, args.action)}))
    else:
        paths = [child(directory, name) for name in args.names]
        if args.action == "trash":
            if paths:
                subprocess.run(["gio", "trash", "--", *map(str, paths)], check=True)
        else:
            for path in paths or [directory]:
                # Launch shortcuts only after an explicit user Open action.
                operation = "launch" if path.suffix == ".desktop" and not path.is_dir() else "open"
                subprocess.run(["gio", operation, str(path) if operation == "launch" else path.as_uri()], check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
