import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    readonly property string home: Quickshell.env("HOME")
    readonly property var tv: Quickshell.screens.find(s => s.name === "HDMI-A-1") ?? null
    property string lastImage: ""
    property string title: ""
    property bool blank: true
    Process {
        id: bridge
        command: ["kitchen-blackout"]
        stdinEnabled: true
        running: true
        onExited: reconnect.restart()
        stdout: SplitParser {
            onRead: data => {
                if (data === "ON" || data === "OFF") root.blank = data === "ON"
                bridge.write(root.blank ? "ON\n" : "OFF\n")
            }
        }
    }
    Timer { id: reconnect; interval: 3000; onTriggered: bridge.running = true }
    PanelWindow {
        screen: root.tv
        visible: !!root.tv && root.blank
        WlrLayershell.namespace: "legion-blackout"
        WlrLayershell.layer: WlrLayer.Overlay
        exclusionMode: ExclusionMode.Ignore
        anchors { top: true; bottom: true; left: true; right: true }
        color: "#000000"
    }

    onTvChanged: if (tv) restore.restart()
    Timer {
        id: restore
        interval: 900
        running: true
        onTriggered: Quickshell.execDetached(["wallpaperctl", "restore"])
    }
    Timer {
        interval: 300000
        running: !!root.tv
        repeat: true
        onTriggered: Quickshell.execDetached(["wallpaperctl", "random"])
    }
    FileView {
        path: root.home + "/.local/state/wallpaper/displayed"
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            const file = text().trim().split("/").pop()
            if (!file || file === root.lastImage) return
            root.lastImage = file
            lookup.running = false
            lookup.command = ["jq", "-r", "--arg", "file", file,
                ".entries[$file] | .englishTitle // .title // empty", root.home + "/Wallpapers/metadata.json"]
            lookup.running = true
        }
    }
    Process {
        id: lookup
        stdout: StdioCollector {
            onStreamFinished: {
                root.title = this.text.trim() || root.lastImage.replace(/\.[^.]+$/, "").replace(/_/g, " ")
                fade.restart()
            }
        }
    }
    SystemClock { id: clock; precision: SystemClock.Minutes }
    property var weather: null
    function symbol(code, day) {
        if (code < 2) return day ? "\uf185" : "\uf186"
        if (code === 2) return day ? "\uf6c4" : "\uf6c3"
        if (code === 3) return "\uf0c2"
        if (code < 50) return "\uf75f"
        if (code >= 95) return "\uf76c"
        if ((code >= 71 && code <= 77) || code >= 85) return "\uf2dc"
        return "\uf73d"
    }
    Timer {
        running: true
        repeat: true
        triggeredOnStart: true
        interval: 900000
        onTriggered: forecast.running = true
    }
    Timer { id: expire; interval: 3600000; onTriggered: root.weather = null }
    Process {
        id: forecast
        // Same Tacoma coordinates as wallpaperctl's daylight fallback.
        command: ["curl", "-fsS", "--max-time", "12", "--retry", "2",
            "https://api.open-meteo.com/v1/forecast?latitude=47.25&longitude=-122.44&current=temperature_2m,weather_code,is_day&temperature_unit=fahrenheit"]
        stdout: StdioCollector {
            onStreamFinished: {
                if (!this.text.trim()) return
                try {
                    const now = JSON.parse(this.text).current
                    if (!Number.isFinite(now.temperature_2m) || !Number.isFinite(now.weather_code)) return
                    root.weather = now
                    expire.restart()
                } catch (error) { console.warn(error) }
            }
        }
    }
    PanelWindow {
        screen: root.tv
        visible: !!root.tv
        WlrLayershell.namespace: "legion-clock"
        WlrLayershell.layer: WlrLayer.Bottom
        exclusionMode: ExclusionMode.Ignore
        mask: Region {}
        color: "transparent"
        implicitWidth: 800
        implicitHeight: 400
        component Label: Text {
            color: "#edffffff"
            font.family: "SF Pro Display"
            font.weight: Font.DemiBold
            font.pixelSize: 42
            style: Text.Raised
            styleColor: "#77000000"
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 42
            text: Qt.formatDate(clock.date, "ddd MMM d")
        }
        Image {
            id: wallpaper
            visible: false
            asynchronous: true
            retainWhileLoading: true
            sourceSize.width: 1920
            source: root.lastImage ? "file://" + root.home + "/Wallpapers/" + encodeURIComponent(root.lastImage) : ""
        }
        Text {
            id: digits
            anchors.fill: parent
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: (clock.date.getHours() % 12 || 12) + Qt.formatTime(clock.date, ":mm")
            font.family: "SF Pro Display"
            font.pixelSize: 220
            font.weight: Font.Bold
            font.letterSpacing: -5
            color: "#e5ffffff"
        }
        ShaderEffect {
            id: lens
            anchors.fill: parent
            visible: wallpaper.status === Image.Ready && status !== ShaderEffect.Error
            property vector2d panel: Qt.vector2d(width, height)
            property vector2d displaySize: Qt.vector2d(root.tv?.width ?? 2400, root.tv?.height ?? 1350)
            property vector2d photoSize: Qt.vector2d(wallpaper.implicitWidth, wallpaper.implicitHeight)
            property var photo: wallpaper
            property var glyph: ShaderEffectSource { sourceItem: digits; hideSource: lens.visible }
            fragmentShader: "file://" + root.home + "/.local/share/quickshell/clock.frag.qsb"
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 305
            spacing: 14
            visible: !!root.weather
            Label {
                anchors.verticalCenter: parent.verticalCenter
                font.family: "Font Awesome 7 Free"
                font.weight: Font.Black
                font.pixelSize: 33
                text: root.weather ? root.symbol(root.weather.weather_code, root.weather.is_day) : ""
            }
            Label { text: root.weather ? Math.round(root.weather.temperature_2m) + "°F" : "" }
        }
    }
    PanelWindow {
        screen: root.tv
        visible: !!root.tv && fade.running
        WlrLayershell.namespace: "legion-caption"
        WlrLayershell.layer: WlrLayer.Bottom
        exclusionMode: ExclusionMode.Ignore
        anchors { left: true; bottom: true; right: true }
        implicitHeight: 300
        mask: Region {}
        color: "transparent"
        Rectangle {
            id: caption
            anchors.fill: parent
            opacity: 0
            gradient: Gradient {
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 1; color: "#88000000" }
            }
            Text {
                anchors { bottom: parent.bottom; left: parent.left; margins: 76 }
                width: parent.width * 0.76
                text: root.title
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.family: "SF Pro Display"
                font.pixelSize: 44
                font.weight: Font.DemiBold
                color: "white"
            }
            SequentialAnimation on opacity {
                id: fade
                running: false
                NumberAnimation { from: 0; to: 1; duration: 650 }
                PauseAnimation { duration: 4500 }
                NumberAnimation { to: 0; duration: 1100 }
            }
        }
    }
}
