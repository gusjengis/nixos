import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("desktop_files", Path(__file__).with_name("desktop-files.py"))
desktop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desktop)


class DesktopFilesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_visible_entries_mime_links_and_literal_urls(self):
        (self.root / ".context").mkdir()
        (self.root / ".hidden").touch()
        (self.root / "Folder").mkdir()
        (self.root / "notes #1%.txt").write_text("hello")
        (self.root / "document.pdf").touch()
        (self.root / "broken").symlink_to(self.root / "missing")
        entries = {item["name"]: item for item in desktop.entries(self.root)}
        self.assertEqual(set(entries), {"Folder", "notes #1%.txt", "document.pdf", "broken"})
        self.assertEqual(entries["Folder"]["icon"], "folder")
        self.assertEqual(entries["document.pdf"]["icon"], "application-pdf")
        self.assertEqual(entries["notes #1%.txt"]["icon"], "text-plain")
        self.assertIn("notes%20%231%25.txt", entries["notes #1%.txt"]["url"])

    def test_new_folder_never_replaces_existing_file_or_link(self):
        (self.root / "untitled folder").write_text("keep")
        (self.root / "untitled folder 2").symlink_to(self.root / "missing")
        self.assertEqual(desktop.new_folder(self.root), "untitled folder 3")
        self.assertEqual((self.root / "untitled folder").read_text(), "keep")
        self.assertEqual(desktop.new_folder(self.root), "untitled folder 4")

    def test_shortcut_label_and_explicit_launch(self):
        shortcut = self.root / "test.desktop"
        shortcut.write_text("[Desktop Entry]\nType=Application\nName=My App\nIcon=kitty\nExec=kitty\n")
        entry = desktop.entries(self.root)[0]
        self.assertEqual(entry["name"], "test.desktop")
        self.assertEqual(entry["displayName"], "My App")
        with patch("sys.argv", ["desktop-files", "open", str(self.root), shortcut.name]), patch.object(desktop.subprocess, "run") as run:
            desktop.main()
        run.assert_called_once_with(["gio", "launch", str(shortcut)], check=True)

    def test_mutations_stay_at_root_and_trash_link_not_target(self):
        for name in ("", ".context", "..", "../other", "folder/file", "/tmp/elsewhere", "bad\x00name"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                desktop.child(self.root, name)
        target = self.root / ".hidden"
        link = self.root / "link"
        link.symlink_to(target)
        self.assertEqual(desktop.child(self.root, "link"), link)

    def test_trash_passes_names_as_arguments(self):
        name = "--literal; $(touch bad)"
        with patch("sys.argv", ["desktop-files", "trash", str(self.root), "--", name]), patch.object(desktop.subprocess, "run") as run:
            desktop.main()
        run.assert_called_once_with(["gio", "trash", "--", str(self.root / name)], check=True)

    def test_dash_prefixed_names_remain_operands(self):
        with patch("sys.argv", ["desktop-files", "open", str(self.root), "--", "--help"]), patch.object(desktop.subprocess, "run") as run:
            desktop.main()
        run.assert_called_once_with(["gio", "open", (self.root / "--help").as_uri()], check=True)

    def drop_fixtures(self):
        source, target = self.root / "source", self.root / "desktop"
        source.mkdir()
        target.mkdir()
        return source, target

    def test_move_multiple_files_folders_and_literal_names(self):
        source, target = self.drop_fixtures()
        file = source / "--notes #1% ; $(touch bad).txt"
        file.write_text("hello")
        folder = source / "Folder"
        folder.mkdir()
        (folder / "nested").write_text("nested")
        names = desktop.transfer(target, [file.as_uri(), folder.as_uri()], "move")
        self.assertEqual(set(names), {file.name, folder.name})
        self.assertEqual((target / file.name).read_text(), "hello")
        self.assertEqual((target / folder.name / "nested").read_text(), "nested")
        self.assertFalse(file.exists())
        self.assertFalse(folder.exists())

    def test_copy_preserves_sources_and_symlinks(self):
        source, target = self.drop_fixtures()
        folder = source / "Folder"
        folder.mkdir()
        (folder / "file").write_text("keep")
        (folder / "link").symlink_to("file")
        broken = source / "broken"
        broken.symlink_to("missing")
        desktop.transfer(target, [folder.as_uri(), broken.as_uri()], "copy")
        self.assertEqual((folder / "file").read_text(), "keep")
        self.assertEqual((target / "Folder/file").read_text(), "keep")
        self.assertEqual(os.readlink(target / "Folder/link"), "file")
        self.assertEqual(os.readlink(target / "broken"), "missing")

    def test_collision_preflights_entire_batch(self):
        source, target = self.drop_fixtures()
        first, second = source / "first", source / "second"
        first.write_text("first")
        second.write_text("second")
        (target / "second").symlink_to("missing")
        for operation in ("copy", "move"):
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                desktop.transfer(target, [first.as_uri(), second.as_uri()], operation)
            self.assertTrue(first.exists())
            self.assertFalse((target / "first").exists())
            self.assertTrue((target / "second").is_symlink())

    def test_folder_copy_rejects_nested_fifo_without_blocking(self):
        source, target = self.drop_fixtures()
        folder = source / "Folder"
        folder.mkdir()
        os.mkfifo(folder / "fifo")
        with self.assertRaises(OSError):
            desktop.transfer(target, [folder.as_uri()], "copy")
        self.assertTrue(folder.exists())

    def test_rejects_remote_invalid_recursive_and_special_files(self):
        source, target = self.drop_fixtures()
        fifo = source / "fifo"
        os.mkfifo(fifo)
        for url in ("https://example.com/file", "file://remote/tmp/file", "file:relative", "file:///tmp/a#fragment", "file:///tmp/a?query", "file:///tmp/a%00b", self.root.as_uri(), fifo.as_uri()):
            with self.subTest(url=url), self.assertRaises((ValueError, OSError)):
                desktop.transfer(target, [url], "copy")
        self.assertFalse(list(target.iterdir()))

    def test_same_desktop_drop_is_noop_and_duplicate_names_rejected(self):
        source, target = self.drop_fixtures()
        file = target / "existing"
        file.write_text("keep")
        self.assertEqual(desktop.transfer(target, [file.as_uri()], "move"), [])
        other = source / "other"
        other.touch()
        with self.assertRaises(ValueError):
            desktop.transfer(target, [other.as_uri(), other.as_uri()], "move")
        self.assertTrue(other.exists())

    def test_copy_and_move_refuse_destination_created_after_preflight(self):
        source, target = self.drop_fixtures()
        file = source / "file"
        file.write_text("source")
        destination = target / "file"
        destination.write_text("keep")
        # Hide the existing target from preflight only, simulating a race.
        original = os.path.lexists
        for operation in ("copy", "move"):
            checks = []
            def raced(path):
                checks.append(path)
                return False if len(checks) == 1 else original(path)
            with self.subTest(operation=operation), patch.object(desktop.os.path, "lexists", side_effect=raced), self.assertRaises((ValueError, FileExistsError)):
                desktop.transfer(target, [file.as_uri()], operation)
            self.assertEqual(destination.read_text(), "keep")
            self.assertEqual(file.read_text(), "source")

    @unittest.skipUnless(shutil.which("quickshell") and shutil.which("context-desktop-files"), "Requires deployed desktop helper and Quickshell")
    def test_live_qml_model_context_switches_and_mutation(self):
        first, second = self.root / "first", self.root / "second"
        first.mkdir()
        second.mkdir()
        (first / "first.txt").touch()
        (first / ".context").mkdir()
        (first / ".context/move.txt").write_text("move fixture")
        environment = dict(os.environ, TEST_DESKTOP_FIRST=str(first), TEST_DESKTOP_SECOND=str(second))
        result = subprocess.run(["quickshell", "-p", str(Path(__file__).with_name("test_desktop_model.qml"))],
                                capture_output=True, text=True, env=environment, timeout=15)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("PASS: desktop model", output)
        self.assertNotIn("FAILED:", output)
        self.assertTrue((second / "untitled folder").is_dir())
        self.assertFalse((first / "untitled folder").exists())
        self.assertTrue((first / "first.txt").exists())
        self.assertEqual((second / "first.txt").read_text(), "")
        self.assertFalse((first / ".context/move.txt").exists())
        self.assertEqual((second / "move.txt").read_text(), "move fixture")


if __name__ == "__main__":
    unittest.main()
