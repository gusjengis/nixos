//@ pragma UseQApplication

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import "bar"
import "state"
import "theme"

// QuickShell launcher shell. Two dedicated popups: a local application launcher
// and a remote launcher (Tailnet host picker, then applications on a chosen
// host). The UI lives in Launcher.qml (and its RequestProcess.qml /
// LaunchProcess.qml helpers).
ShellRoot {
    id: root

    Bar {
        openLauncher: () => Quickshell.execDetached(["vicinae", "toggle"])
    }

    ExternalContextMenus {}
    Satellite {}

    LazyLoader {
        active: DesktopFeatures.contexts
        source: "DesktopContexts.qml"
    }

    Variants {
        model: DesktopFeatures.contexts ? Quickshell.screens : []

        delegate: Component {
            Dock {}
        }
    }

    IpcHandler {
        target: "focusGuard"
        function suspend(): void { FocusGuard.suspended = true; }
        function resume(): void { FocusGuard.suspended = false; }
    }

    IpcHandler {
        target: "launcher"
        function toggle(): void {
            if (localLauncher.visible)
                localLauncher.visible = false;
            else
                localLauncher.open("local");
        }
        function remote(): void {
            remoteLauncher.open("hosts");
        }
        function tools(): void {
            if (toolsLauncher.visible)
                toolsLauncher.visible = false;
            else
                toolsLauncher.open("tools");
        }
        function failure(message: string): void {
            remoteLauncher.error = message;
            remoteLauncher.visible = true;
        }
    }

    IpcHandler {
        target: "wallpaper"
        function toggle(): void {
            wallpaperOverlay.toggle();
        }
        function open(): void {
            wallpaperOverlay.show();
        }
    }

    // CTRL + dictation key: see Capture.qml and hyprland/config/keybinds.lua.
    IpcHandler {
        target: "capture"
        function open(): void { if (capture.item) capture.item.open(); }
        function released(): void { if (capture.item) capture.item.released(); }
        function cancel(): void { if (capture.item) capture.item.cancel(); }
    }

    Component.onCompleted: Quickshell.execDetached(["wallpaperctl", "restore"])

    Timer {
        id: wallpaperCycle
        interval: 300000
        repeat: true
        running: true
        onTriggered: {
            if (!wallpaperOverlay.visible)
                Quickshell.execDetached(["wallpaperctl", "random"]);
        }
    }

    FileView {
        path: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state")
            + "/wallpaper/current"
        watchChanges: true
        onTextChanged: wallpaperCycle.restart()
    }

    Launcher {
        id: localLauncher
        initialMode: "local"
    }

    Launcher {
        id: remoteLauncher
        initialMode: "hosts"
    }

    Launcher {
        id: toolsLauncher
        initialMode: "tools"
    }

    // The wallpaper itself is the preview surface; the overlay only draws the
    // title and the search field.
    WallpaperOverlay {
        id: wallpaperOverlay
    }

    LazyLoader {
        id: capture
        active: DesktopFeatures.personal
        source: "Capture.qml"
    }
}
