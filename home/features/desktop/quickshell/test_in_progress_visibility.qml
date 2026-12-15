import QtQuick
import Quickshell
import "config" as Desktop
import "config/state"

ShellRoot {
    id: root
    Desktop.InProgressVisibility { id: visibility }
    Component { id: restoredVisibility; Desktop.InProgressVisibility {} }
    function check(condition, message) {
        if (!condition) throw new Error(message);
    }
    Component.onCompleted: {
        try {
            DesktopSessions.contextCatalog = { active_context: "first", contexts: [
                {id: "first", work_widget_visible: false}, {id: "second"}
            ]};
            check(!visibility.shownOn("eDP-1"), "Hidden context must restore its preference");
            const restored = restoredVisibility.createObject(root);
            check(!restored.shownOn("eDP-1"), "New widget instance must restore catalog preference");
            restored.destroy();
            visibility.toggle("eDP-1");
            visibility.toggle("DP-1");
            DesktopSessions.contextCatalog = { active_context: "second", contexts: [
                {id: "first", work_widget_visible: false}, {id: "second"}
            ]};
            check(visibility.shownOn("eDP-1"), "Other contexts default to visible");
            visibility.toggle("DP-1");
            DesktopSessions.contextCatalog = { active_context: "first", contexts: [
                {id: "first", work_widget_visible: false}, {id: "second"}
            ]};
            check(!visibility.shownOn("eDP-1"), "Returning to hidden context restores visibility");
            DesktopSessions.contextCatalog = { active_context: "first", contexts: [
                {id: "first", work_widget_visible: true, work_widget_monitors: {"eDP-1": false}}, {id: "second"}
            ]};
            check(!visibility.shownOn("eDP-1"), "Monitor override hides only its screen");
            check(visibility.shownOn("DP-1"), "Other monitor remains visible");
            check(visibility.shownOn("new-monitor"), "New monitor inherits context default");
            visibility.toggle(""); // Unknown focus must not enqueue a write.
            DesktopSessions.contextCatalog = { active_context: "", contexts: [] };
            visibility.toggle("DP-1"); // No saved owner must not enqueue a write.
        } catch (error) {
            console.error("FAILED:", error);
            Qt.quit();
        }
    }
    Timer {
        interval: 50
        repeat: true
        running: true
        onTriggered: {
            if (visibility.busy) return;
            console.log("PASS: per-context visibility and queued owner isolation");
            Qt.quit();
        }
    }
    Timer {
        interval: 10000
        running: true
        onTriggered: { console.error("FAILED: visibility timed out"); Qt.quit(); }
    }
}
