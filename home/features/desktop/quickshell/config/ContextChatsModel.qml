import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property string contextId: ""
    property var chats: []
    property int total: 0
    property bool loaded: false
    property string error: ""

    onContextIdChanged: {
        chats = [];
        total = 0;
        loaded = false;
        error = "";
        delay.restart();
    }

    function refresh() {
        if (!contextId || request.running) return;
        request.owner = contextId;
        request.running = true;
    }

    property var delay: Timer {
        interval: 120
        onTriggered: root.refresh()
    }
    property var poll: Timer {
        interval: 5000
        repeat: true
        running: root.contextId !== ""
        onTriggered: root.refresh()
    }
    property var request: Process {
        id: request
        property string owner: ""
        command: ["opencode-context-chats", "preview", "--owner", owner]
        stdout: StdioCollector { id: output }
        stderr: StdioCollector { id: errors }
        onExited: (code, status) => {
            if (owner !== root.contextId) {
                delay.restart();
                return;
            }
            try {
                if (code !== 0 || status !== 0)
                    throw new Error(errors.text.trim() || "Chats unavailable");
                const value = JSON.parse(output.text);
                if (value.context_id !== owner || !Array.isArray(value.chats))
                    throw new Error("Invalid chat preview response");
                root.chats = value.chats;
                root.total = value.total;
                root.error = (value.errors || []).join("\n");
            } catch (error) {
                root.chats = [];
                root.total = 0;
                root.error = error.message;
            }
            root.loaded = true;
        }
    }
}
