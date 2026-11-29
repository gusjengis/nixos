import QtQuick
import QtQuick.Controls
import Quickshell
import "config" as Desktop
import "config/state" as State

// Run with qs -p this-file using an unused HYPRLAND_INSTANCE_SIGNATURE so the
// singleton cannot read or act on real desktop state. No windows are shown.
ShellRoot {
    Desktop.SessionPicker { id: picker }

    function check(condition, message) {
        if (!condition) {
            Qt.exit(1);
            throw new Error(message);
        }
    }

    function findItem(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const result = findItem(child, name);
            if (result) return result;
        }
        return null;
    }

    Timer {
        running: true
        interval: 300
        onTriggered: {
            const state = State.DesktopSessions;
            state.snapshot = {
                active: "s1", previous: "s2",
                sessions: [
                    { id: "s1", name: "Working", window_count: 2, windows: ["0xone", "0xtwo"] },
                    { id: "s2", name: "Runtime only", window_count: 0 }
                ]
            };
            state.contextCatalog = { contexts: [
                { id: "context-one", name: "Working", runtime_id: "s1" },
                { id: "context-two", name: "Saved only", runtime_id: null }
            ] };

            check(!picker.dispensary, "Default menu must be runtime switcher");
            check(picker.results.length === 2, "Switcher must show both live sessions");
            check(picker.results.every(item => item.runtime_id === item.id), "Switcher must use runtime IDs");
            check(!picker.results.some(item => item.name === "Saved only"), "Saved-only context leaked into switcher");
            const gallery = findItem(picker.contentItem, "session-gallery");
            check(gallery && gallery.currentItem, "Gallery creates session cards");
            check(Array.isArray(gallery.currentItem.session.windows), "Card ownership must retain JS arrays, not GridView QVariant wrappers");
            check(gallery.currentItem.session.windows[0] === "0xone", "Card receives exact owned window IDs");
            picker.submit(true);
            check(state.pendingAction === "", "Switcher must not create contexts");

            picker.dispensary = true;
            check(picker.results.length === 2, "Dispensary must list saved contexts");
            check(picker.results.every(item => item.persistent), "Runtime-only session leaked into dispensary");
            check(picker.results.some(item => item.runtime_id === "s1"), "Running saved context must remain in dispensary");
            picker.beginClose();
            check(picker.closeTarget === null, "Dispensary must not close live sessions");

            picker.dispensary = false;
            state.snapshot = { active: "", sessions: [] };
            check(picker.results.length === 0, "Switcher must update when sessions close");
            picker.submit(false);
            check(state.pendingAction === "", "Empty switcher must not create contexts");

            state.snapshot = { active: "s0", sessions: Array.from({ length: 9 }, (_, index) => ({
                id: "s" + index, name: "Context " + index, window_count: 0
            })) };
            const scrollBar = gallery.ScrollBar.vertical;
            const search = findItem(picker.contentItem, "session-picker-search");
            picker.screenSize = Qt.size(1920, 1080);
            check(gallery.columns === 3 && gallery.height === 3 * gallery.cellHeight,
                "Wide monitor must fit all nine contexts in three whole rows");
            check(gallery.count === 9 && scrollBar.policy === ScrollBar.AlwaysOff,
                "All contexts fit without scrolling");

            picker.screenSize = Qt.size(1280, 720);
            check(gallery.columns === 2 && gallery.height === 2 * gallery.cellHeight,
                `Short monitor must show only complete rows (columns ${gallery.columns}, height ${gallery.height}, cell ${gallery.cellHeight}, budget ${picker.galleryBudget})`);
            check(scrollBar.policy === ScrollBar.AlwaysOn, "Overflow must show a persistent scrollbar");
            check(picker.margins.top + picker.shadowPadding + picker.bodyHeight <= 720 - 24,
                "Panel body must leave room at the bottom of the monitor");
            gallery.currentIndex = gallery.count - 1;

            Qt.callLater(() => {
                const last = gallery.currentItem;
                check(last && last.session.id === "s8" && gallery.contentY > 0
                    && last.y >= gallery.contentY && last.y + last.height <= gallery.contentY + gallery.height,
                    "Navigating to the last context must reveal its entire card");

                search.text = "Context 8";
                Qt.callLater(() => {
                    check(gallery.count === 1 && gallery.currentItem.session.id === "s8"
                        && gallery.height === gallery.cellHeight && scrollBar.policy === ScrollBar.AlwaysOff,
                        "Filtering must shrink the gallery and clear overflow");
                    console.log("Session picker: runtime/dispensary guards, responsive growth, overflow and filtering passed");
                    Qt.quit();
                });
            });
        }
    }
}
