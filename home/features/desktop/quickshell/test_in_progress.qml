import QtQuick
import Quickshell
import "config" as Desktop
import "config/state" as State

// Run with isolated CONTEXT_ROOT and fixture UUIDs; no desktop mutations.
ShellRoot {
    id: root
    property int stage: 0
    property var widgetComponent: Qt.createComponent("config/InProgressWidget.qml")
    property var widgetInstance: null
    Component.onCompleted: {
        State.DesktopSessions.contextCatalog = {
            active_context: Quickshell.env("TEST_CONTEXT_FIRST"), contexts: [], nodes: []
        };
        widgetInstance = widgetComponent.createObject(root);
    }
    Desktop.InProgressModel {
        id: notebook
        contextId: Quickshell.env("TEST_CONTEXT_FIRST")
    }

    function check(condition, message) {
        if (!condition) throw new Error(message);
    }

    Timer {
        interval: 50
        repeat: true
        running: true
        onTriggered: {
            try {
                check(widgetComponent.status !== Component.Error, widgetComponent.errorString());
                check(widgetInstance !== null, "Work widget must instantiate with real card delegates");
                if (!notebook.loaded || notebook.busy) return;
                check(!notebook.error, notebook.error);
                if (root.stage === 0) {
                    check(notebook.cards.length === 91, "Must collect every paginated In-Progress and Todo card");
                    check(notebook.cards[0].status === "Todo", "Todo must be above In-Progress");
                    check(notebook.cards.slice(1).every(card => card.status === "In-Progress"), "Every In-Progress card must remain below Todo");
                    if (Quickshell.env("TEST_CONTEXT_CHILD")) {
                        check(notebook.cards.every(card => card.owner_context_id === Quickshell.env("TEST_CONTEXT_CHILD")), "Nested cards retain their original owner");
                        check(notebook.cards.every(card => card.context === "Parent / Child" && card.path.startsWith("Child/")), "Nested cards expose context labels and mounted paths");
                    }
                    root.stage = 1;
                    notebook.contextId = Quickshell.env("TEST_CONTEXT_SECOND");
                    check(notebook.cards.length === 0 && !notebook.loaded, "Switch must clear previous cards immediately");
                } else if (root.stage === 1) {
                    check(notebook.cards.length === 0, "Empty context must not inherit another notebook");
                    root.stage = 2;
                    notebook.contextId = Quickshell.env("TEST_CONTEXT_FIRST");
                    // Switch while request is still in flight; its reply must be discarded.
                    notebook.contextId = Quickshell.env("TEST_CONTEXT_SECOND");
                } else if (root.stage === 2) {
                    check(notebook.cards.length === 0, "Late response must not leak cards across contexts");
                    root.stage = 3;
                    notebook.contextId = "";
                    check(!notebook.loaded && !notebook.cards.length, "No saved context must clear model");
                    notebook.contextId = Quickshell.env("TEST_CONTEXT_FIRST");
                } else {
                    check(notebook.cards.length === 91, "Must recover after rapid switching and no owner");
                    console.log("PASS: In-Progress filtering, pagination, empty state, context switching, stale-response isolation");
                    Qt.quit();
                }
            } catch (error) {
                console.error("FAILED:", error);
                Qt.quit();
            }
        }
    }
    Timer {
        interval: 15000
        running: true
        onTriggered: { console.error("FAILED: notebook model timed out"); Qt.quit(); }
    }
}
