import QtQuick
import Quickshell
import Quickshell.Io
import "state"

Scope {
    ContextDesktop {}
    InProgressWidget {}

    IpcHandler {
        target: "sessions"
        function toggle(): void { contextOrganizer.visible = false; sessionPicker.toggle(false); }
        function dispensary(): void { sessionPicker.visible = false; contextOrganizer.toggle(); }
        function moveWindow(address: string): void {
            if (contextOrganizer.visible || DesktopSessions.busy) return;
            sessionPicker.visible = false;
            contextOrganizer.openForWindow(address);
        }
    }

    SessionPicker { id: sessionPicker }
    ContextOrganizer { id: contextOrganizer }
}
