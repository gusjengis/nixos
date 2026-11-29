import QtQuick
import Quickshell
import Quickshell.Wayland
import "config" as Desktop
import "config/state" as State
import "config/bar" as Bar

ShellRoot {
    id: root
    property int stage: 0
    Desktop.Dock { id: dock; modelData: Quickshell.screens[0] }
    Desktop.InProgressWidget { id: widget }
    Bar.MonitorModes { id: workModes }

    function check(condition, message) {
        if (!condition) throw new Error(message);
    }
    function modes(owner) {
        return (owner.contentItem ? owner.contentItem.data : owner.children).find(child => child.hugeMargins !== undefined);
    }
    function setMode(owner, enabled) {
        const state = {};
        state[dock.modelData.name] = enabled;
        (owner === widget ? workModes : modes(owner)).hugeMargins = state;
    }
    Timer {
        interval: 100
        running: true
        repeat: true
        onTriggered: {
            try {
                if (root.stage === 0) {
                    check(dock.modelData, "Wayland screen required");
                    setMode(dock, true);
                    check(!dock.autoHide && dock.visible && dock.exclusiveZone === 0, "Margins on keeps dock visible without global reservation");
                    setMode(dock, false);
                    check(dock.autoHide && !dock.visible && dock.exclusiveZone === 0, "Margins off hides dock and releases reservation");
                    dock.revealed = true;
                    check(dock.visible, "Edge reveal shows dock");
                    check(dock.exclusionMode === ExclusionMode.Ignore, "Revealed dock must overlay windows: " + dock.exclusionMode);
                    root.stage = 1;
                } else {
                    check(!dock.revealed && !dock.visible, "Dock hides after pointer leaves");
                    setMode(dock, true);
                    check(dock.visible && dock.exclusiveZone === 0, "Restoring margins restores dock without resizing other workspaces");
                    modes(dock).hugeMargins = {};
                    check(!dock.autoHide && dock.visible, "Unconfigured monitors retain normal dock");
                    State.DesktopSessions.contextCatalog = {active_context: "", contexts: [], nodes: []};
                    setMode(widget, false);
                    check(workModes.hidesWorkWidget(dock.modelData.name, 1), "Margins off hides kanban on occupied workspace");
                    check(!workModes.hidesWorkWidget(dock.modelData.name, 0), "Empty workspace reveals kanban");
                    check(!workModes.hidesWorkWidget("unconfigured-monitor", 1), "Other monitors remain independent");
                    setMode(widget, true);
                    check(!workModes.hidesWorkWidget(dock.modelData.name, 1), "Restoring margins reveals kanban over occupied workspace");
                    console.log("PASS: margin toggle dock and kanban visibility");
                    Qt.quit();
                }
            } catch (error) {
                console.error("FAILED:", error, error.stack);
                Qt.quit();
            }
        }
        // Allow the dock's pointer-leave timer to run between stages.
        Component.onCompleted: interval = 500
    }
    Timer {
        interval: 10000
        running: true
        onTriggered: { console.error("FAILED: timed out"); Qt.quit(); }
    }
}
