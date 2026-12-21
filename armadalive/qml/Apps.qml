import QtQuick

// Apps, and a Library tab with one folder per ES-DE system (shown only when ES-DE has games).
Item {
    id: page
    property string tab: "apps"
    readonly property bool hasLibrary: apps.systemFolders.length > 0
    readonly property bool library: tab === "library" && hasLibrary
    readonly property bool busy: apps_.opened !== "" || apps_.picking >= 0 || lib.opened !== ""
    AppGrid { id: apps_; anchors.fill: parent; visible: !page.library; enabled: visible }
    AppGrid { id: lib; anchors.fill: parent; library: true; visible: page.library; enabled: visible }
    Row {
        visible: page.hasLibrary && !page.busy
        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 4 }
        spacing: 8
        Repeater {
            model: [{ key: "apps", label: Tr.t("Apps") }, { key: "library", label: Tr.t("Library") }]
            delegate: Rectangle {
                readonly property bool on: (modelData.key === "library") === page.library
                height: 30; width: tabLabel.width + 28; radius: Theme.radius
                color: on ? Theme.accent : Theme.card
                border.color: on ? Theme.accent : Theme.border; border.width: Theme.borderW
                Text { id: tabLabel; anchors.centerIn: parent; text: modelData.label; color: parent.on ? Theme.accentText : Theme.text; font.pixelSize: 14 }
                MouseArea { anchors.fill: parent; onClicked: page.tab = modelData.key }
            }
        }
    }
}
