import QtQuick
import Quickshell
import "state"

Scope {
    id: root
    property string contextId: DesktopSessions.contextCatalog.active_context || ""
    property string heldMonitor: ""

    // Visibility is transient, never restored from context metadata or a reload.
    function shownOn(monitorName) {
        return contextId !== "" && heldMonitor !== "" && heldMonitor === monitorName;
    }

    function press(monitorName) {
        // Ignore repeated presses so changing focus cannot move a held board.
        if (contextId && monitorName && !heldMonitor) heldMonitor = monitorName;
    }

    function release() {
        heldMonitor = "";
    }

    onContextIdChanged: release()
}
