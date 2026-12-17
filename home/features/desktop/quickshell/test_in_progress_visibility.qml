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
            const contexts = [
                {id: "first", work_widget_visible: true, work_widget_monitors: {"eDP-1": true}},
                {id: "second"}
            ];
            DesktopSessions.contextCatalog = {active_context: "first", contexts: contexts};
            check(!visibility.shownOn("eDP-1"), "Old visible preferences must not restore the widget");
            visibility.press("eDP-1");
            check(visibility.shownOn("eDP-1"), "Press must show the focused monitor");
            check(!visibility.shownOn("DP-1"), "Hold must not show other monitors");
            visibility.press("DP-1");
            check(visibility.shownOn("eDP-1"), "Repeated press must keep the original monitor");
            DesktopSessions.contextCatalog = {active_context: "first", contexts: contexts};
            check(visibility.shownOn("eDP-1"), "Catalog refresh must preserve an active hold");
            const restored = restoredVisibility.createObject(root);
            check(!restored.shownOn("eDP-1"), "New widget instance must start hidden even during a hold");
            restored.destroy();
            visibility.release();
            check(!visibility.shownOn("eDP-1"), "Release must hide immediately");
            DesktopSessions.contextCatalog = {active_context: "first", contexts: contexts};
            check(!visibility.shownOn("eDP-1"), "Catalog refresh must not resurrect a released widget");
            visibility.release();
            visibility.press("");
            check(!visibility.shownOn(""), "Unknown focus must not show the widget");
            visibility.press("eDP-1");
            DesktopSessions.contextCatalog = {active_context: "second", contexts: contexts};
            check(!visibility.shownOn("eDP-1"), "Context switch must cancel the hold");
            visibility.press("DP-1");
            check(visibility.shownOn("DP-1"), "Contexts without preferences can be shown while held");
            visibility.release();
            DesktopSessions.contextCatalog = {active_context: "first", contexts: contexts};
            check(!visibility.shownOn("eDP-1"), "Returning to a context must stay hidden");
            DesktopSessions.contextCatalog = {active_context: "", contexts: []};
            visibility.press("DP-1");
            check(!visibility.shownOn("DP-1"), "Runtime-only context must stay hidden");
            console.log("PASS: hold-to-show visibility");
        } catch (error) {
            console.error("FAILED:", error);
        }
        Qt.callLater(() => Qt.quit());
    }
}
