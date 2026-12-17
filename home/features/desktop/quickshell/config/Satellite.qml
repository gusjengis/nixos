import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "theme"

PanelWindow {
    id: hud
    anchors.top: true
    margins.top: 38
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "quickshell-satellite"
    WlrLayershell.layer: WlrLayer.Overlay
    mask: Region {}
    color: "transparent"
    implicitWidth: Math.min(640, screen.width - 24)
    implicitHeight: 148
    visible: dismiss.running || pill.opacity > 0

    property bool speaking: false
    property bool finished: false
    property string caption: "Listening…"

    function show(text, done, duration) {
        speaking = false;
        finished = done;
        caption = text;
        dismiss.interval = duration;
        dismiss.restart();
    }

    function receive(event, data) {
        if (event === "wake_word_detected" || event === "listening") {
            show("Listening…", false, 30000);
        } else if (dismiss.running && !finished) {
            switch (event) {
            case "speech_detected": speaking = true; break;
            case "thinking": show("Thinking…", false, 12000); break;
            case "stt_text":
                const text = data?.text?.trim();
                if (text) show(text, true, Math.min(8500, 2800 + text.length * 45));
                break;
            case "pipeline_error": show("I didn’t catch that", true, 2200); break;
            case "idle": case "disconnected": case "wake_word_rejected": dismiss.stop(); break;
            }
        }
    }

    Timer { id: dismiss }
    Process {
        id: events
        // -n keeps the subscription open when the unused send side finishes.
        command: ["/bin/sh", "-c", 'test -x "$1" || exit 77; exec "$1" -u -n -t ws://127.0.0.1:6055/v1 -',
                  "satellite", (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/assist-satellite/events"]
        running: true
        stdout: SplitParser {
            onRead: line => {
                let message;
                try { message = JSON.parse(line); } catch (_) { return; }
                if (message.event === "wake_word_detected" || message.event === "listening")
                    demo.stop();
                hud.receive(message.event, message.data);
            }
        }
        onExited: code => {
            if (code !== 77) reconnect.restart();
        }
    }
    Timer { id: reconnect; interval: 5000; onTriggered: events.running = true }

    IpcHandler {
        target: "satellite"
        function preview(): void { demo.restart(); }
    }
    SequentialAnimation {
        id: demo
        ScriptAction { script: hud.receive("wake_word_detected") }
        PauseAnimation { duration: 950 }
        ScriptAction { script: hud.receive("speech_detected") }
        PauseAnimation { duration: 1750 }
        ScriptAction { script: hud.receive("stt_text", {text: "Set a timer for five minutes"}) }
    }

    Rectangle {
        id: pill
        anchors.horizontalCenter: parent.horizontalCenter
        y: 12 * opacity
        width: Math.min(hud.width - 32, label.implicitWidth + 94)
        height: Math.max(58, label.height + 30)
        radius: 29
        opacity: dismiss.running ? 1 : 0
        scale: 0.88 + 0.12 * opacity
        gradient: Gradient {
            GradientStop { position: 0; color: "#f32d2c39" }
            GradientStop { position: 1; color: "#f7101119" }
        }
        border.color: "#55ffffff"
        Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: 320; easing.type: Easing.OutQuint } }
        Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -1
            radius: parent.radius + 1
            color: "transparent"
            border.color: "#60000000"
        }
        Row {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            height: 36
            property real phase: 0
            NumberAnimation on phase {
                running: dismiss.running && !hud.finished
                loops: Animation.Infinite
                from: 0; to: Math.PI * 2; duration: hud.speaking ? 540 : 1550
            }
            Repeater {
                model: ["#56f2e0", "#65cfff", "#a59aff", "#df8fff", "#ff86b7"]
                Rectangle {
                    required property int index
                    required property string modelData
                    anchors.verticalCenter: parent.verticalCenter
                    width: 4; radius: 2
                    color: modelData
                    readonly property real pulse: 0.5 + 0.5 * Math.sin(parent.phase + index * 1.4)
                    height: 5 + [10, 22, 29, 19, 10][index] * (hud.finished ? 0.5 :
                        hud.speaking ? 0.22 + 0.78 * pulse : 0.15 + 0.38 * pulse)
                }
            }
        }
        Item {
            x: 68
            width: pill.width - 90
            height: pill.height
            clip: true
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                width: hud.width - 126
                text: hud.caption
                textFormat: Text.PlainText
                font.family: Theme.fontFamily
                font.pixelSize: 20
                font.weight: Font.Medium
                color: "#faf9ff"
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
            }
        }
    }
}
