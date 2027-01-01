import QtQuick
import QtQuick.Window

// Guides for the game in front, read on the bottom screen while it runs on the top one (guides.py): Steam Community guides of a
// Steam game and your own files in ~/Documents/Guides/<game>/. Only touch works here; the controller stays with the game.
// The guide you were reading opens again where you stopped; Back goes to the list.
Item {
    id: page
    property bool presentationActive: true
    readonly property bool presented: presentationActive && visible
    readonly property var s: nowPlaying.state
    readonly property string gameKey: (s.key || "") + "|" + (s.title || "")
    readonly property var list: guides.list
    readonly property var doc: guides.doc
    readonly property bool reading: doc.id !== undefined && doc.id !== ""
    readonly property int fontSize: guides.fontSize

    function sync() { if (presented && s.kind === "game") guides.show(s.key || "", s.title || "") }
    onGameKeyChanged: sync()
    onPresentedChanged: { if (presented) sync(); else if (reader.item) reader.item.keep() }
    Component.onCompleted: sync()
    Component.onDestruction: { if (reader.item) reader.item.keep(); if (guides) guides.flush() }

    // ---- the list ------------------------------------------------------------------------------------------------------------
    Flickable {
        id: chooser
        anchors.fill: parent
        visible: !page.reading
        contentHeight: col.height + 32
        clip: true
        Column {
            id: col
            x: 16; y: 16
            width: chooser.width - 32
            spacing: 10

            Text { width: parent.width; wrapMode: Text.WordWrap; color: Theme.text; font.pixelSize: 22; font.weight: Font.DemiBold; text: Tr.t("Guides") + "  ·  " + (page.s.title || "") }

            Text { visible: (page.list.local || []).length > 0; color: Theme.muted; font.pixelSize: 13; text: Tr.t("Your files") }
            Repeater { model: page.list.local || []; delegate: guideRow }

            Text { visible: page.list.steamState !== "" && page.list.steamState !== undefined; color: Theme.muted; font.pixelSize: 13; text: Tr.t("Steam Community, best rated") }
            Text {
                visible: text !== ""
                width: parent.width
                wrapMode: Text.WordWrap
                color: Theme.muted
                font.pixelSize: 14
                text: page.list.steamState === "loading" ? (listSlow.slow ? Tr.t("Steam is slow to answer.") : Tr.t("Loading…"))
                      : page.list.steamState === "offline" ? Tr.t("Steam cannot be reached. Guides you have read before stay readable.")
                      : page.list.steamState === "empty" ? Tr.t("Steam sent no guides for this game. It sometimes does that; try again.") : ""
                // one shot while the list loads (no timer runs otherwise): after 20 s the page offers to try again
                Timer {
                    id: listSlow
                    property bool slow: false
                    interval: 20000
                    running: page.presented && page.list.steamState === "loading"
                    onRunningChanged: if (running) slow = false
                    onTriggered: slow = true
                }
            }
            PillButton {
                visible: page.list.steamState === "offline" || page.list.steamState === "empty" || (page.list.steamState === "loading" && listSlow.slow)
                label: Tr.t("Try again")
                onClicked: guides.refreshList()
            }
            Repeater { model: page.list.steam || []; delegate: guideRow }

            Rectangle {
                width: parent.width
                height: folderCol.height + 24
                radius: Theme.radius
                color: Theme.card
                border.width: Theme.borderW
                border.color: Theme.border
                Column {
                    id: folderCol
                    x: 12; y: 12
                    width: parent.width - 24
                    spacing: 8
                    Text {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        color: Theme.muted
                        font.pixelSize: 13
                        text: Tr.t("Your own guides: put PDF, Markdown, text or HTML files, pictures (maps) or a links.txt with web addresses in this folder:")
                    }
                    Text { width: parent.width; wrapMode: Text.WrapAnywhere; color: Theme.text; font.pixelSize: 13; text: page.list.folder || "" }
                    PillButton {
                        visible: page.list.folderExists === false && (page.list.folder || "") !== ""
                        label: Tr.t("Create folder")
                        onClicked: guides.makeFolder()
                    }
                }
            }
        }
    }

    Component {
        id: guideRow
        Rectangle {
            width: col.width
            height: Math.max(64, rowText.height + 20)
            radius: Theme.radius
            color: rowTap.pressed ? Theme.accentSoft : Theme.card
            border.width: Theme.borderW
            border.color: Theme.border
            Accessible.role: Accessible.Button
            Accessible.name: modelData.title
            Rectangle {
                id: thumb
                visible: !!modelData.preview
                x: 10; anchors.verticalCenter: parent.verticalCenter
                width: 48; height: 48
                radius: Theme.radius / 2
                color: Theme.circle
                clip: true
                Image { anchors.fill: parent; source: modelData.preview || ""; asynchronous: true; fillMode: Image.PreserveAspectCrop; sourceSize.width: 96 }
            }
            Text {
                visible: !modelData.preview
                x: 10; width: 48
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignHCenter
                color: Theme.accent
                font.pixelSize: 13
                font.weight: Font.DemiBold
                text: ({ pdf: "PDF", md: "MD", txt: "TXT", html: "HTML", image: "IMG", url: "WEB" })[modelData.kind] || ""
            }
            Column {
                id: rowText
                x: 70; width: parent.width - 80
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Text { width: parent.width; elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.WordWrap; color: Theme.text; font.pixelSize: 16; font.weight: Font.Medium; text: modelData.title }
                Text {
                    visible: text !== ""
                    width: parent.width
                    elide: Text.ElideRight
                    color: Theme.muted
                    font.pixelSize: 12
                    text: [modelData.rating > 0 ? "★".repeat(modelData.rating) : "", modelData.author || "",
                           modelData.progress > 0 ? modelData.progress + " %" : "",
                           modelData.kind === "steam" || modelData.kind === "url" ? (modelData.saved ? Tr.t("offline") : "") : ""].filter(x => !!x).join("  ·  ")
                }
            }
            TapHandler { id: rowTap; onTapped: guides.open(modelData.id) }
        }
    }

    // ---- the guide -----------------------------------------------------------------------------------------------------------
    Loader {
        id: reader
        anchors.fill: parent
        active: page.reading
        sourceComponent: readerView
    }

    Component {
        id: readerView
        Item {
            id: r
            readonly property bool pdf: page.doc.kind === "pdf"
            property bool contents: false
            property bool finding: false
            property string zoomed: ""
            property int topIndex: 0

            function topBlock() {
                const i = blocks.indexAt(20, blocks.contentY + 2)
                return i < 0 ? 0 : i
            }
            function keep() {
                if (page.doc.state !== "ok") return
                if (pdf) { guides.keepPlace(page.doc.id, 0, 0, pdfView.item ? pdfView.item.page : 0); return }
                const i = topBlock(), item = blocks.itemAtIndex(i)
                guides.keepPlace(page.doc.id, i, item ? Math.max(0, Math.round(blocks.contentY - item.y)) : 0, 0)
            }
            function go(i) { blocks.positionViewAtIndex(i, ListView.Beginning); keep() }
            property string restored: ""
            function restore() {
                if (page.doc.state !== "ok" || pdf || blocks.count === 0 || restored === page.doc.id) return
                restored = page.doc.id
                blocks.positionViewAtIndex(Math.min(page.doc.index || 0, blocks.count - 1), ListView.Beginning)
                blocks.contentY += page.doc.offset || 0
            }
            Connections { target: guides; function onDocChanged() { Qt.callLater(r.restore) } }
            Component.onCompleted: Qt.callLater(restore)
            // a new text size keeps the same block at the top
            Connections {
                target: guides
                function onFontChanged() {
                    const i = r.topBlock()
                    Qt.callLater(() => { blocks.positionViewAtIndex(i, ListView.Beginning); r.keep() })
                }
            }

            // header: back, title, text size, contents, find
            Rectangle {
                id: head
                width: parent.width
                height: 52
                color: Theme.card
                Row {
                    id: leftSide
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    PillButton { label: "‹ " + Tr.t("Back"); onClicked: { r.keep(); guides.close() } }
                }
                Text {
                    anchors { left: leftSide.right; leftMargin: 10; right: tools.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    elide: Text.ElideRight
                    color: Theme.text
                    font.pixelSize: 15
                    font.weight: Font.Medium
                    text: page.doc.title || ""
                }
                Row {
                    id: tools
                    anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    PillButton { visible: !r.pdf; label: "A−"; implicitWidth: 46; onClicked: guides.setFontSize(page.fontSize - 1) }
                    PillButton { visible: !r.pdf; label: "A+"; implicitWidth: 46; onClicked: guides.setFontSize(page.fontSize + 1) }
                    PillButton { visible: !r.pdf && (page.doc.toc || []).length > 1; label: "≡"; implicitWidth: 46; primary: r.contents; onClicked: { r.finding = false; r.contents = !r.contents } }
                    PillButton { visible: !r.pdf; label: "⌕"; implicitWidth: 46; primary: r.finding; onClicked: { r.contents = false; r.finding = !r.finding } }
                }
            }
            // how far into the guide
            Rectangle {
                anchors.top: head.bottom
                z: 1
                height: 2
                color: Theme.accent
                visible: blocks.count > 0 && !r.pdf
                width: blocks.count > 0 ? parent.width * Math.min(1, (r.topIndex + 1) / blocks.count) : 0
            }

            // find in the guide (the on-screen keyboard comes up for it)
            Rectangle {
                id: findBar
                anchors.top: head.bottom
                anchors.topMargin: 2
                width: parent.width
                height: r.finding ? 52 : 0
                visible: r.finding
                color: Theme.card
                property int hit: -1
                Rectangle {
                    anchors { left: parent.left; leftMargin: 10; right: findNext.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    height: 38
                    radius: Theme.pill(height)
                    color: Theme.circle
                    TextInput {
                        id: findText
                        anchors { fill: parent; leftMargin: 14; rightMargin: 14 }
                        verticalAlignment: TextInput.AlignVCenter
                        color: Theme.text
                        font.pixelSize: 16
                        clip: true
                        onActiveFocusChanged: shell.textFocus(activeFocus)
                        onAccepted: findNext.clicked()
                        onTextChanged: findBar.hit = -1
                    }
                    Text {
                        visible: findText.text === ""
                        anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                        color: Theme.muted
                        font.pixelSize: 16
                        text: Tr.t("Find in the guide")
                    }
                }
                PillButton {
                    id: findNext
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    label: findBar.hit === -2 ? Tr.t("Not found") : Tr.t("Next")
                    onClicked: {
                        const i = guides.find(findText.text, findBar.hit >= 0 ? findBar.hit + 1 : r.topBlock())
                        findBar.hit = i < 0 ? -2 : i
                        if (i >= 0) r.go(i)
                    }
                }
                onVisibleChanged: if (visible) findText.forceActiveFocus(); else findText.focus = false
            }

            Item {
                id: body
                anchors { top: findBar.bottom; topMargin: 2; left: parent.left; right: parent.right; bottom: parent.bottom }

                Empty {
                    visible: page.doc.state !== "ok"
                    text: page.doc.state === "error" ? Tr.t("This guide could not be loaded. It needs an internet connection the first time.")
                          : docSlow.slow ? Tr.t("Steam is slow to answer.") : Tr.t("Loading…")
                }
                Timer {
                    id: docSlow
                    property bool slow: false
                    interval: 20000
                    running: page.presented && page.doc.state === "loading"
                    onRunningChanged: if (running) slow = false
                    onTriggered: slow = true
                }
                PillButton {
                    visible: page.doc.state === "error" || (page.doc.state === "loading" && docSlow.slow)
                    anchors { horizontalCenter: parent.horizontalCenter; top: parent.verticalCenter; topMargin: 60 }
                    label: Tr.t("Try again")
                    onClicked: guides.reload()
                }

                // PDF guides: Qt's PDF viewer where the system has it, else pages drawn by PyMuPDF
                Loader {
                    id: pdfView
                    anchors.fill: parent
                    active: r.pdf && page.doc.state === "ok"
                    source: "GuidePdf.qml"
                    onLoaded: item.open(page.doc.pdf, page.doc.page || 0)
                }
                Loader {
                    anchors.fill: parent
                    active: r.pdf && page.doc.state === "ok" && pdfView.status === Loader.Error
                    sourceComponent: ManualImages { source: page.doc.pdf || ""; backend: guidePages; presentationActive: page.presented }
                }

                ListView {
                    id: blocks
                    anchors { fill: parent; leftMargin: 14; rightMargin: 14 }
                    visible: !r.pdf && page.doc.state === "ok"
                    model: r.pdf ? null : guides.blocks
                    clip: true
                    spacing: 10
                    reuseItems: true
                    cacheBuffer: 600
                    boundsBehavior: Flickable.StopAtBounds
                    header: Item { height: 12 }
                    footer: Item { height: 40 }
                    onMovementEnded: r.keep()
                    onContentYChanged: r.topIndex = r.topBlock()
                    delegate: Item {
                        id: cell
                        required property int index
                        required property string kind
                        required property string text
                        required property string src
                        required property int level
                        required property string size
                        required property bool spoiler
                        required property int w
                        required property int h
                        property bool revealed: false
                        ListView.onReused: revealed = false
                        width: blocks.width
                        height: kind === "hr" ? 17 : kind === "img" ? picture.height : words.height + (kind === "h" ? 12 : 0)

                        Rectangle { visible: cell.kind === "hr"; y: 8; width: parent.width; height: 1; color: Theme.border }

                        Text {
                            id: words
                            visible: cell.kind !== "img" && cell.kind !== "hr"
                            y: cell.kind === "h" ? 12 : 0
                            width: parent.width
                            wrapMode: cell.kind === "pre" ? Text.WrapAnywhere : Text.Wrap
                            color: Theme.text
                            linkColor: Theme.accent
                            baseUrl: page.doc.base || ""
                            textFormat: cell.kind === "md" ? Text.MarkdownText : (cell.kind === "pre" || cell.kind === "h") ? Text.PlainText : Text.RichText
                            font.family: cell.kind === "pre" ? "monospace" : (Theme.fontFamily || Qt.application.font.family)
                            font.pixelSize: cell.kind === "h" ? Math.round(page.fontSize * (cell.level <= 1 ? 1.45 : cell.level === 2 ? 1.25 : 1.1))
                                            : cell.kind === "pre" ? Math.max(10, page.fontSize - 3) : page.fontSize
                            font.weight: cell.kind === "h" ? Font.DemiBold : Font.Normal
                            lineHeight: cell.kind === "pre" ? 1.0 : 1.18
                            text: cell.kind === "img" || cell.kind === "hr" ? "" : !cell.spoiler ? cell.text
                                  : cell.text.replace(/style="SPOILER"/g, cell.revealed ? 'style="background-color:' + Theme.circle + '"'
                                                                                         : 'style="background-color:' + Theme.muted + ';color:' + Theme.muted + '"')
                            onLinkActivated: link => { const id = guides.guideLink(link); if (id !== "") { r.keep(); guides.open(id) } }
                            TapHandler { enabled: cell.spoiler; onTapped: cell.revealed = !cell.revealed }
                        }

                        Rectangle {
                            id: picture
                            visible: cell.kind === "img"
                            readonly property real full: cell.size === "thumb" ? Math.min(parent.width * 0.45, 240) : parent.width
                            width: cell.kind !== "img" ? 0 : (cell.w > 0 ? Math.min(full, cell.w) : full)
                            height: cell.kind !== "img" ? 0 : cell.w > 0 ? width * cell.h / cell.w
                                    : (image.status === Image.Ready && image.implicitWidth > 0 ? width * image.implicitHeight / image.implicitWidth : width * 0.56)
                            radius: 6
                            color: image.status === Image.Ready ? "transparent" : Theme.circle
                            clip: true
                            Image {
                                id: image
                                anchors.fill: parent
                                source: cell.kind === "img" ? cell.src : ""
                                asynchronous: true
                                fillMode: Image.PreserveAspectFit
                                sourceSize.width: Math.min(1280, Math.ceil(picture.full * Screen.devicePixelRatio))
                            }
                            TapHandler { enabled: cell.kind === "img"; onTapped: r.zoomed = cell.src }
                        }
                    }
                }

                // contents: the guide's headings
                Rectangle {
                    anchors.fill: parent
                    visible: r.contents
                    color: Theme.bg
                    ListView {
                        anchors { fill: parent; margins: 12 }
                        clip: true
                        spacing: 4
                        model: r.contents ? page.doc.toc : []
                        delegate: Rectangle {
                            width: ListView.view.width
                            height: 44
                            radius: Theme.radius / 2
                            color: tocTap.pressed ? Theme.accentSoft : Theme.card
                            Text {
                                anchors { left: parent.left; leftMargin: 12 + 16 * Math.max(0, modelData.level - 1); right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                elide: Text.ElideRight
                                color: Theme.text
                                font.pixelSize: modelData.level <= 1 ? 16 : 14
                                font.weight: modelData.level <= 1 ? Font.Medium : Font.Normal
                                text: modelData.title
                            }
                            TapHandler { id: tocTap; onTapped: { r.contents = false; r.go(modelData.index) } }
                        }
                    }
                }
            }

            // a picture from the guide, full screen: drag to move, pinch or double-tap to zoom, tap ✕ to close
            Rectangle {
                anchors.fill: parent
                visible: r.zoomed !== ""
                color: "black"
                Flickable {
                    id: zf
                    anchors.fill: parent
                    contentWidth: Math.max(width, zimg.width)
                    contentHeight: Math.max(height, zimg.height)
                    clip: true
                    property real zoom: 1
                    onVisibleChanged: zoom = 1
                    Image {
                        id: zimg
                        anchors.centerIn: parent
                        width: zf.width * zf.zoom
                        height: zf.height * zf.zoom
                        source: r.zoomed
                        asynchronous: true
                        fillMode: Image.PreserveAspectFit
                        sourceSize.width: 2048
                    }
                    PinchHandler {
                        target: null
                        property real startZoom: 1
                        onActiveChanged: if (active) startZoom = zf.zoom
                        onActiveScaleChanged: zf.zoom = Math.max(1, Math.min(5, startZoom * activeScale))
                    }
                    TapHandler { onDoubleTapped: zf.zoom = zf.zoom > 1.5 ? 1 : 2.5 }
                }
                PillButton { anchors { top: parent.top; right: parent.right; margins: 12 } label: "✕"; onClicked: r.zoomed = "" }
            }
        }
    }
}
