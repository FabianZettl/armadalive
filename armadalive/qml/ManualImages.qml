import QtQuick

// The manual's pages as pictures (see manuals.py), scrolling like a long page. The Guides page shows PDF guides with it too.
Item {
    id: root
    property bool presentationActive: true
    readonly property bool presented: presentationActive && visible
    property string source: nowPlaying.state.manual
    property var backend: manuals
    function sync() {
        if (!presented) backend.setActive(false)
        backend.load(source)
        if (presented) backend.setActive(true)
    }
    onSourceChanged: sync()
    onPresentedChanged: sync()
    Component.onCompleted: sync()
    Component.onDestruction: if (backend) backend.load("")

    Empty { visible: pages.count === 0; text: root.backend.error === "nopdf" ? Tr.t("Manuals need PyMuPDF (pip install pymupdf).") : (root.backend.error === "badpdf" ? Tr.t("This manual could not be read.") : Tr.t("Loading…")) }
    ListView {
        id: pages
        anchors.fill: parent
        clip: true
        spacing: 8
        model: root.backend.model
        delegate: Image {
            width: ListView.view.width
            height: implicitHeight > 0 ? width * implicitHeight / implicitWidth : width
            source: model.display
            asynchronous: true
            fillMode: Image.PreserveAspectFit
        }
    }
}
