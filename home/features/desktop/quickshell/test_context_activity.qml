import QtQuick
import Quickshell
import "config" as Desktop

// Run through test_context_activity.py: both subprocess commands are fixtures.
ShellRoot {
    Desktop.ContextActivityPreview {
        id: preview
        width: 500
        height: 600
        contextId: "old"
    }
    Desktop.ContextChatsModel {
        id: invalid
        contextId: "mismatch"
    }
    property int ticks: 0
    property int phase: 0

    function check(condition, message) {
        if (!condition) throw new Error(message);
    }
    Timer {
        running: true
        repeat: true
        interval: 100
        onTriggered: {
            try {
                ticks++;
                if (ticks === 3) preview.contextId = "new";
                if (ticks > 3) check(!preview.listing.includes("STALE"), "Old context response leaked");
                if (phase === 0 && invalid.loaded) {
                    check(invalid.error === "Invalid chat preview response", "Mismatched response must fail");
                    invalid.contextId = "failed";
                    phase = 1;
                } else if (phase === 1 && invalid.loaded) {
                    check(invalid.error.includes("Fixture failure"), "Subprocess error must be visible");
                    invalid.contextId = "empty";
                    phase = 2;
                } else if (phase === 2 && invalid.loaded) {
                    check(invalid.chats.length === 0 && !invalid.error, "Empty context is not an error");
                    phase = 3;
                }
                if (ticks > 10 && phase === 3
                        && preview.listing.includes("Newest <chat>")
                        && preview.listing.includes("Active task")
                        && preview.listing.includes("Queued task")) {
                    check(preview.listing.indexOf("Newest <chat>") < preview.listing.indexOf("KANBAN"), "Chats must come first");
                    check(preview.listing.indexOf("Active task") < preview.listing.indexOf("Queued task"), "Active work must precede Todo");
                    check(preview.listing.includes("1 in progress / 1 todo"), "Kanban counts missing");
                    check(preview.listing.includes("Showing latest 1"), "Truncated chats must be labelled");
                    preview.active = false;
                    console.log("Context activity: chat-first layout, Kanban, stale response guards, errors and empty states passed");
                    Qt.quit();
                }
                check(ticks < 60, "Timed out waiting for chat and notebook previews");
            } catch (error) {
                console.error("FAILED:", error);
                Qt.quit();
            }
        }
    }
}
