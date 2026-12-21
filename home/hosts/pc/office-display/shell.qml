import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    property bool blank: true
    property int revision: 0
    readonly property var monitor: Quickshell.screens.find(s => s.name === "HDMI-A-1") ?? null

    Process {
        id: bridge
        command: ["office-display", "bridge"]
        stdinEnabled: true
        running: true
        onExited: Qt.quit()
        stdout: SplitParser {
            onRead: data => {
                const state = JSON.parse(data);
                root.revision = state.revision;
                root.blank = state.blank;
                acknowledge.restart();
            }
        }
    }

    // Allow the opaque surface to map before acknowledging it to HA.
    Timer {
        id: acknowledge
        interval: 150
        onTriggered: {
            bridge.write(JSON.stringify({
                ack: root.revision,
                blank: root.blank,
                available: !!root.monitor && (!root.blank || cover.visible)
            }) + "\n");
        }
    }
    onMonitorChanged: acknowledge.restart()

    PanelWindow {
        id: cover
        screen: root.monitor
        visible: !!root.monitor && root.blank
        WlrLayershell.namespace: "office-blackout"
        WlrLayershell.layer: WlrLayer.Overlay
        exclusionMode: ExclusionMode.Ignore
        anchors { top: true; bottom: true; left: true; right: true }
        color: "#000000"
        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.BlankCursor
        }
    }
}
