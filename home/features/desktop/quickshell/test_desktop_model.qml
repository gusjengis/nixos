import QtQuick
import Quickshell
import "config" as Desktop

ShellRoot {
    id: root
    property int stage: 0
    property string first: Quickshell.env("TEST_DESKTOP_FIRST")
    property string second: Quickshell.env("TEST_DESKTOP_SECOND")
    Desktop.DesktopFilesModel { id: files; directory: root.first }
    function check(value, message) { if (!value) throw new Error(message); }
    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            try {
                if (!files.loaded || files.busy) return;
                if (root.stage < 5) root.check(!files.error, files.error);
                if (root.stage === 0) {
                    root.check(files.entries.length === 1 && files.entries[0].name === "first.txt", "Read context home, exclude metadata");
                    files.directory = root.second;
                    root.check(!files.loaded && !files.entries.length, "Clear old icons immediately");
                    root.stage = 1;
                } else if (root.stage === 1) {
                    root.check(files.entries.length === 0, "Empty context must stay empty");
                    files.directory = root.first;
                    files.directory = root.second;
                    root.stage = 2;
                } else if (root.stage === 2) {
                    root.check(files.entries.length === 0, "Reject late previous-context listing");
                    files.run("new-folder", []);
                    root.stage = 3;
                } else if (root.stage === 3) {
                    if (files.entries.length === 0) { files.refresh(); return; }
                    root.check(files.entries.length === 1 && files.entries[0].name === "untitled folder", "Create in originating desktop folder");
                    files.run("copy", ["file://" + root.first + "/first.txt"]);
                    root.stage = 4;
                } else if (root.stage === 4) {
                    if (files.entries.length !== 2) { files.refresh(); return; }
                    root.check(files.entries.some(entry => entry.name === "first.txt"), "Drop copy appears on desktop");
                    files.run("move", ["file://" + root.first + "/first.txt"]);
                    root.stage = 5;
                } else if (root.stage === 5) {
                    root.check(files.actionError.includes("already exists"), "Collision error reaches desktop");
                    files.refresh();
                    root.stage = 6;
                } else if (root.stage === 6) {
                    root.check(files.error.includes("already exists"), "Refresh preserves transfer error");
                    files.run("move", ["file://" + root.first + "/.context/move.txt"]);
                    root.stage = 7;
                } else if (root.stage === 7) {
                    root.check(!files.error, files.error);
                    if (files.entries.length !== 3) { files.refresh(); return; }
                    root.check(files.entries.some(entry => entry.name === "move.txt"), "Move drop appears on desktop");
                    files.directory = "";
                    root.check(!files.loaded && !files.entries.length && !files.error, "No owner clears desktop and errors");
                    console.log("PASS: desktop model listing, context switch, stale response, new folder, copy/move drops, collision, no owner");
                    Qt.quit();
                }
            } catch (error) { console.error("FAILED:", error); Qt.quit(); }
        }
    }
    Timer {
        interval: 10000; running: true
        onTriggered: { console.error("FAILED: desktop model timeout"); Qt.quit(); }
    }
}
