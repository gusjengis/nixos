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
            check(!visibility.shown, "Hidden context must restore its preference");
            const restored = restoredVisibility.createObject(root);
            check(!restored.shown, "New widget instance must restore catalog preference");
            restored.destroy();
            visibility.toggle();
            visibility.toggle();
            DesktopSessions.contextCatalog = { active_context: "second", contexts: [
                {id: "first", work_widget_visible: false}, {id: "second"}
            ]};
            check(visibility.shown, "Other contexts default to visible");
            visibility.toggle();
            DesktopSessions.contextCatalog = { active_context: "first", contexts: [
                {id: "first", work_widget_visible: false}, {id: "second"}
            ]};
            check(!visibility.shown, "Returning to hidden context restores visibility");
            DesktopSessions.contextCatalog = { active_context: "first", contexts: [
                {id: "first", work_widget_visible: true}, {id: "second"}
            ]};
            check(visibility.shown, "Published preference updates must apply immediately");
            DesktopSessions.contextCatalog = { active_context: "", contexts: [] };
            visibility.toggle(); // No saved owner must not enqueue a write.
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
