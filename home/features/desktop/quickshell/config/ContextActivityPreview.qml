import QtQuick
import QtQuick.Controls
import "theme"

Rectangle {
    id: root
    property string directory: ""
    property string configuredDirectory: directory
    property string targetDirectory: directory
    property bool directoryAvailable: true
    property bool editable: false
    signal editRequested()
    property bool active: true
    property string contextId: ""
    readonly property string listing: {
        if (!contextId) return "Select a saved context to preview chats and tasks.";
        const recent = chats.chats.map(chat => "• " + chat.title).join("\n\n");
        const activeCards = notebook.cards.filter(card => card.status === "In-Progress");
        const queued = notebook.cards.filter(card => card.status === "Todo");
        let text = "RECENT CHATS" + (chats.total ? "  (" + chats.total + ")" : "") + "\n\n";
        text += recent || (chats.error ? "Chats unavailable." : chats.loaded ? "No chats yet." : "Loading chats…");
        if (chats.total > chats.chats.length) text += "\n\nShowing latest " + chats.chats.length + ".";
        if (chats.error) text += "\n\n" + chats.error;
        text += "\n\nKANBAN  ·  " + activeCards.length + " in progress / " + queued.length + " todo\n";
        if (activeCards.length) text += "\nIn progress\n" + activeCards.map(card => "• " + card.title).join("\n");
        if (queued.length) text += "\n\nTodo\n" + queued.map(card => "• " + card.title).join("\n");
        if (notebook.error) text += "\n\nNotebook unavailable: " + notebook.error;
        else if (!notebook.loaded) text += "\n\nLoading tasks…";
        else if (!notebook.cards.length) text += "\nNo work queued.";
        return text;
    }

    color: "#212630"
    border.color: "#393f4c"

    ContextChatsModel {
        id: chats
        contextId: root.active ? root.contextId : ""
    }
    InProgressModel {
        id: notebook
        contextId: root.active ? root.contextId : ""
    }

    Text {
        id: heading
        anchors.top: parent.top; anchors.topMargin: 18
        anchors.left: parent.left; anchors.leftMargin: 17
        text: "WORKING DIRECTORY"
        color: "#9caac0"
        font { family: Theme.fontFamily; pixelSize: 11; weight: Font.DemiBold; letterSpacing: 1.3 }
    }
    Text {
        id: path
        anchors.top: heading.bottom; anchors.topMargin: 10
        anchors.left: parent.left; anchors.leftMargin: 17
        anchors.right: parent.right; anchors.rightMargin: 17
        text: (root.configuredDirectory || "No context selected") + (root.editable ? "  ✎" : "")
        textFormat: Text.PlainText
        wrapMode: Text.WrapAnywhere
        color: root.editable ? "#a4c4ee" : "#d4ddec"
        font { family: Theme.fontFamily; pixelSize: 13 }
        MouseArea {
            anchors.fill: parent
            enabled: root.editable
            cursorShape: Qt.PointingHandCursor
            onClicked: root.editRequested()
        }
    }
    Text {
        id: resolvedPath
        anchors.top: path.bottom; anchors.topMargin: 8
        anchors.left: parent.left; anchors.leftMargin: 17
        anchors.right: parent.right; anchors.rightMargin: 17
        text: !root.directoryAvailable ? "Unavailable: " + root.targetDirectory + "\nUsing context folder: " + root.directory
            : root.configuredDirectory !== root.targetDirectory ? root.targetDirectory : ""
        visible: !!text
        textFormat: Text.PlainText
        wrapMode: Text.WrapAnywhere
        color: root.directoryAvailable ? "#9caac0" : "#edc58a"
        font { family: Theme.fontFamily; pixelSize: 12 }
    }
    Flickable {
        id: activityScroll
        anchors.top: resolvedPath.visible ? resolvedPath.bottom : path.bottom; anchors.topMargin: 14
        anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        clip: true
        contentWidth: width
        contentHeight: Math.max(height, listingText.implicitHeight + 25)
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Connections {
            target: root
            function onContextIdChanged() { activityScroll.contentY = 0; }
        }
        Text {
            id: listingText
            x: 17; y: 5
            width: parent.width - 34
            text: root.listing
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            color: "#b9c6d9"
            font { family: "monospace"; pixelSize: 12 }
        }
    }
}
