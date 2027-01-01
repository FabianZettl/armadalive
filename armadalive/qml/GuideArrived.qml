import QtQuick

// A guide sent to the Thor (guideinbox.py) was filed under a game: this banner says which, for 12 s, with Open and Other game.
// Nothing runs while no guide arrives: the one-shot timer only starts with a banner.
Item {
    id: root
    anchors.fill: parent
    property var info: ({})
    property bool shown: false
    z: 60

    Connections {
        target: guideInbox
        function onArrived(info) {
            root.info = info
            root.shown = info.kind !== "other"
            if (root.shown) hide.restart()
            if (typeof guides !== "undefined" && guides) guides.refreshLocal()
        }
    }
    Timer { id: hide; interval: 12000; onTriggered: root.shown = false }

    Rectangle {
        id: card
        anchors.horizontalCenter: parent.horizontalCenter
        y: 10 * win.u
        width: Math.min(parent.width - 30 * win.u, 540 * win.u)
        height: col.height + 24 * win.u
        radius: Theme.radius * win.u
        color: Theme.card
        border.color: Theme.accent
        border.width: 2
        opacity: root.shown ? 1 : 0
        visible: opacity > 0.01
        Behavior on opacity { NumberAnimation { duration: Theme.dur(200) } }
        Column {
            id: col
            x: 14 * win.u; y: 12 * win.u
            width: parent.width - 28 * win.u
            spacing: 10 * win.u
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                color: Theme.text
                font.pixelSize: 16 * win.u
                text: (root.info.kind === "link" ? Tr.t("New guide link for %1") : Tr.t("New guide for %1")).arg(root.info.title || "") + ": " + (root.info.name || "")
            }
            Row {
                spacing: 10 * win.u
                PillButton {
                    label: Tr.t("Open")
                    primary: true
                    onClicked: { root.shown = false; Nav.go = "guide" }
                }
                PillButton {
                    label: Tr.t("Other game")
                    onClicked: { hide.stop(); picker.games = guideInbox.games(); picker.shown = true }
                }
                PillButton { label: "✕"; onClicked: root.shown = false }
            }
        }
    }

    Sheet {
        id: picker
        property var games: []
        title: Tr.t("Which game is it for?")
        onShownChanged: if (!shown) root.shown = false
        Repeater {
            model: picker.games
            delegate: Rectangle {
                width: parent ? parent.width : 0
                height: 48
                radius: Theme.radius / 2
                color: pickTap.pressed || modelData.key === root.info.key ? Theme.accentSoft : Theme.circle
                Text { anchors { left: parent.left; leftMargin: 14; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } elide: Text.ElideRight; color: Theme.text; font.pixelSize: 16; text: modelData.title }
                TapHandler {
                    id: pickTap
                    onTapped: {
                        if (guideInbox.moveTo(modelData.key, modelData.title)) {
                            root.info = Object.assign({}, root.info, { key: modelData.key, title: modelData.title })
                            if (typeof guides !== "undefined" && guides) guides.refreshLocal()
                        }
                        picker.shown = false
                    }
                }
            }
        }
    }
}
