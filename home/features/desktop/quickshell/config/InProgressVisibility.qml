import QtQuick
import Quickshell
import Quickshell.Io
import "state"

Scope {
    id: root
    property string contextId: DesktopSessions.contextCatalog.active_context || ""
    readonly property bool shown: ((DesktopSessions.contextCatalog.contexts || []).find(context => context.id === root.contextId) || {}).work_widget_visible !== false
    property var pendingToggles: []
    property bool writing: false
    readonly property bool busy: writing || pendingToggles.length > 0

    function toggle() {
        if (!contextId) return;
        // Capture the owner now, not when a queued write eventually starts.
        pendingToggles = pendingToggles.concat([contextId]);
        writeNextToggle();
    }

    function writeNextToggle() {
        if (writing || !pendingToggles.length) return;
        // Process.running changes asynchronously; reserve the slot immediately.
        writing = true;
        visibilityRequest.didStart = false;
        visibilityRequest.command = ["contextctl", "toggle-work-widget", pendingToggles[0]];
        pendingToggles = pendingToggles.slice(1);
        visibilityRequest.running = true;
    }

    Process {
        id: visibilityRequest
        property bool didStart: false
        onStarted: didStart = true
        onRunningChanged: {
            if (!running && root.writing && !didStart)
                Qt.callLater(() => {
                    if (!root.writing || visibilityRequest.running || visibilityRequest.didStart) return;
                    DesktopSessions.report("Cannot start contextctl to save Kanban visibility.");
                    root.writing = false;
                    root.writeNextToggle();
                });
        }
        stderr: StdioCollector { id: visibilityErrors }
        onExited: (code, status) => {
            root.writing = false;
            DesktopSessions.contextFile.reload();
            if (code !== 0 || status !== 0)
                DesktopSessions.report(visibilityErrors.text.trim() || "Cannot save Kanban visibility.");
            Qt.callLater(root.writeNextToggle);
        }
    }
}
