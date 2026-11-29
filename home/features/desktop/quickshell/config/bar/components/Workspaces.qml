import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "../../theme"
import "../../state"

RowLayout {
    id: root

    required property var barScreen
    signal launcherRequested()
    readonly property var monitor: Hyprland.monitorFor(barScreen)
    property var workspaceState: []
    readonly property var windowState: Hyprland.toplevels.values.map(toplevel => toplevel.lastIpcObject)
    readonly property var activeWorkspace: monitor && monitor.lastIpcObject ? monitor.lastIpcObject.activeWorkspace : null
    readonly property string activeWorkspaceName: activeWorkspace ? (activeWorkspace.address || activeWorkspace.name || "") : ""
    property int activeNumber: 0
    property var visibleWorkspaceNumbers: []
    property bool refreshPending: false
    readonly property var specialWorkspaces: [
        {
            "name": "terminal",
            "glyph": "\uf489",
            // Octicon draws its frame well inside the em box.
            "glyphSize": 20
        },
        {
            "name": "browser",
            "glyph": "\uf268"
        },
        {
            "name": "calendar",
            "glyph": "\uf073"
        },
        {
            "name": "gpt",
            "logo": "icons/chatgpt.svg"
        },
        {
            "name": "gis",
            "glyph": "\uf279"
        },
        {
            "name": "db",
            "glyph": "\uf1c0"
        },
        {
            "name": "slack",
            "logo": "icons/slack.svg"
        },
        {
            "name": "discord",
            "logo": "icons/discord.svg"
        },
        {
            "name": "notes",
            "logo": "icons/obsidian.svg"
        },
        {
            "name": "music",
            "logo": "icons/qobuz.svg"
        },
        {
            "name": "musicassistant",
            "glyph": "\uf025"
        },
        {
            "name": "email",
            "glyph": "\uf0e0"
        },
        {
            "name": "home",
            "logo": "icons/home-assistant.svg"
        }
    ]
    readonly property var occupiedSpecialWorkspaces: specialWorkspaces.filter(entry => {
        if (!DesktopFeatures.contexts) return false;
        const workspace = root.specialWorkspace(entry.name);
        return workspace && root.monitor && workspace.monitor === root.monitor.name && workspace.windows > 0;
    })
    spacing: 4

    function workspaceName(number) {
        return root.monitor ? DesktopSessions.workspaceName(number, root.monitor.name) : "";
    }

    function occupied(number) {
        // Hyprland's workspace window count includes pinned windows following
        // the active workspace. They must not keep the previous slot visible.
        const name = root.workspaceName(number);
        return name !== "" && windowState.some(window => window && window.mapped && !window.pinned && window.workspace && (window.workspace.address || window.workspace.name) === name);
    }

    function updateWorkspaceSlots() {
        const numbers = [];
        let current = 0;
        for (let number = 1; number <= 10; number++) {
            const name = root.workspaceName(number);
            const active = name !== "" && name === root.activeWorkspaceName;
            if (active)
                current = number;
            if (active || root.occupied(number))
                numbers.push(number);
        }

        // IPC and session snapshots can arrive separately. Keep the previous
        // slots until the active workspace can be resolved in the new snapshot.
        if (current === 0)
            return;
        root.activeNumber = current;
        root.visibleWorkspaceNumbers = numbers;
    }

    onActiveWorkspaceNameChanged: updateWorkspaceSlots()
    onWorkspaceStateChanged: updateWorkspaceSlots()
    onWindowStateChanged: updateWorkspaceSlots()

    function specialWorkspace(name) {
        return workspaceState.find(workspace => (workspace.address || workspace.name) === DesktopSessions.specialName(name));
    }

    function specialWorkspaceActive(name) {
        const special = root.monitor && root.monitor.lastIpcObject ? root.monitor.lastIpcObject.specialWorkspace : null;
        return !!special && (special.address || special.name) === DesktopSessions.specialName(name);
    }

    function refreshState() {
        Hyprland.refreshMonitors();
        Hyprland.refreshToplevels();
        if (workspaceRequest.running)
            refreshPending = true;
        else
            workspaceRequest.running = true;
    }

    Process {
        id: workspaceRequest
        command: ["hyprctl", "-j", "workspaces"]
        stdout: StdioCollector { id: workspaceOutput }

        onExited: (code, status) => {
            if (code === 0 && status === 0) {
                try {
                    root.workspaceState = JSON.parse(workspaceOutput.text);
                } catch (error) {
                    console.warn("Cannot parse Hyprland workspaces:", error);
                }
            }
            if (root.refreshPending) {
                root.refreshPending = false;
                workspaceRequest.running = true;
            }
        }
    }

    Component.onCompleted: {
        updateWorkspaceSlots();
        refreshState();
    }

    Connections {
        target: DesktopFeatures.contexts ? DesktopSessions : null
        function onSnapshotChanged() {
            root.updateWorkspaceSlots();
            root.refreshState();
        }
    }

    // macOS reference at 1x: Apple center x=27, app-title ink starts x=53.
    // BarWindow supplies the first 10px; this item supplies the next 34px.
    Rectangle {
        implicitWidth: 34
        implicitHeight: Theme.barItemHeight
        Layout.rightMargin: -4
        radius: Theme.radius
        color: appleMouse.containsMouse ? Theme.barHoverFill : "transparent"
        Accessible.role: Accessible.Button
        Accessible.name: "Open launcher"
        Accessible.onPressAction: root.launcherRequested()

        Text {
            anchors.centerIn: parent
            text: "\uf8ff"
            color: Theme.barText
            font { family: Theme.fontFamily; pixelSize: 20 }
        }
        MouseArea {
            id: appleMouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: root.launcherRequested()
        }
    }

    Rectangle {
        visible: DesktopFeatures.contexts
        implicitWidth: sessionLabel.implicitWidth + 22
        implicitHeight: Theme.barItemHeight
        radius: Theme.radius
        color: sessionMouse.containsMouse ? Theme.barHoverFill : "transparent"
        Text {
            id: sessionLabel
            anchors.fill: parent
            anchors.leftMargin: 9
            anchors.rightMargin: 13
            verticalAlignment: Text.AlignVCenter
            text: (DesktopSessions.atHome ? "⌂  " : "") + DesktopSessions.activeName
            textFormat: Text.PlainText
            color: DesktopSessions.error ? Theme.danger : Theme.barText
            font { family: Theme.fontFamily; pixelSize: 13; weight: Font.Bold }
        }
        MouseArea {
            id: sessionMouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: Quickshell.execDetached(["qs", "ipc", "call", "sessions", "toggle"])
        }
    }

    Connections {
        target: Hyprland
        function onRawEvent(event) {
            const relevant = ["workspace", "workspacev2", "createworkspace", "createworkspacev2", "destroyworkspace", "destroyworkspacev2", "moveworkspace", "moveworkspacev2", "openwindow", "closewindow", "movewindow", "movewindowv2", "pin", "activespecial"];
            if (relevant.indexOf(event.name) !== -1)
                root.refreshState();
        }
    }

    Repeater {
        // Model the display slots, not workspace identities: an empty-workspace
        // switch changes the number in place without removing a layout item.
        model: root.visibleWorkspaceNumbers.length

        delegate: Rectangle {
            required property int index
            readonly property int number: root.visibleWorkspaceNumbers[index]
            readonly property bool active: root.activeNumber === number
            readonly property bool occupied: root.occupied(number)

            implicitWidth: 28
            implicitHeight: 26
            radius: Theme.radius
            // Monochrome, following the wallpaper: the active workspace is a
            // solid barText chip with an inverted number; everything else
            // floats on the wallpaper. Occupied numbers are full strength,
            // empty ones muted.
            color: active ? Theme.barText : mouse.containsMouse ? Theme.barHoverFill : "transparent"

            Text {
                anchors.centerIn: parent
                // text: ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"][parent.index]
                text: parent.number
                color: parent.active ? Theme.barTextInverse : parent.occupied ? Theme.barText : Theme.barContentIsDark ? Qt.rgba(0, 0, 0, 0.35) : Theme.barMuted
                font {
                    family: Theme.fontFamily
                    pixelSize: Theme.fontSize
                    weight: Font.DemiBold
                }
            }

            MouseArea {
                id: mouse
                anchors.fill: parent
                hoverEnabled: true
                onClicked: {
                    if (root.monitor)
                        DesktopSessions.selectWorkspace(parent.number, root.monitor.name);
                }
            }
        }
    }

    RowLayout {
        visible: root.occupiedSpecialWorkspaces.length > 0
        Layout.leftMargin: 4
        spacing: 4

        Repeater {
            model: root.occupiedSpecialWorkspaces

            delegate: Rectangle {
                required property var modelData
                readonly property var workspace: root.specialWorkspace(modelData.name)
                readonly property bool active: root.specialWorkspaceActive(modelData.name)

                implicitWidth: 28
                implicitHeight: 26
                radius: Theme.radius
                // Chip only while the special workspace is shown.
                color: active ? Theme.barText : specialMouse.containsMouse ? Theme.barHoverFill : "transparent"

                Text {
                    anchors.centerIn: parent
                    text: typeof parent.modelData.glyph === "string" ? parent.modelData.glyph : ""
                    visible: text !== ""
                    color: parent.active ? Theme.barTextInverse : Theme.barText
                    font {
                        family: Theme.iconFontFamily
                        pixelSize: parent.modelData.glyphSize || 16
                    }
                }

                Image {
                    id: brandIcon
                    anchors.centerIn: parent
                    width: 17
                    height: 17
                    visible: source.toString() !== ""
                    source: typeof parent.modelData.logo === "string" ? parent.modelData.logo : ""
                    cache: false
                    fillMode: Image.PreserveAspectFit
                    layer.enabled: true
                    layer.effect: MultiEffect {
                        colorization: 1
                        colorizationColor: brandIcon.parent.active ? Theme.barTextInverse : Theme.barText
                    }
                }

                MouseArea {
                    id: specialMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        if (root.monitor)
                            DesktopSessions.toggleSpecial(parent.modelData.name, root.monitor.name);
                    }
                }
            }
        }
    }
}
