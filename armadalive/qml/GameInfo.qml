import QtQuick

// The game in front: what ES-DE or Steam's store knows about it (description, genre, developer, year, rating), your play time with it
// (Steam's own count too), Steam's achievements and its pictures. Reached by tapping the Game page and then Info.
Flickable {
    id: page
    property bool presentationActive: true
    readonly property bool presented: presentationActive && visible
    readonly property var s: nowPlaying.state
    property var d: ({})
    function refresh() {
        if (presented)
            d = gameinfo.of(s.system || "", s.path || "", s.key || "", s.title || "")
    }
    onSChanged: refresh()
    readonly property string gameKey: s.key || ""
    onGameKeyChanged: more = false
    onPresentedChanged: {
        if (presented) refresh()
        else gameinfo.suspend()
    }
    Component.onCompleted: refresh()
    Component.onDestruction: if (gameinfo) gameinfo.suspend()
    Connections { target: gameinfo; function onUpdated() { page.refresh() } }
    Connections { target: history; function onChanged() { page.refresh() } }
    readonly property real m: 16
    contentHeight: col.height + 2 * m
    clip: true

    function span(sec) {
        const h = Math.floor(sec / 3600), mi = Math.round((sec % 3600) / 60)
        return h > 0 ? h + " h " + (mi < 10 ? "0" : "") + mi + " m" : Math.max(mi, sec > 0 ? 1 : 0) + " min"
    }
    function stars(r) { const n = Math.round(r); return "★★★★★".slice(0, n) + "☆☆☆☆☆".slice(0, 5 - n) }
    function when(t) {
        if (!t) return "–"
        const then = new Date(t * 1000), now = new Date()
        const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(then.getFullYear(), then.getMonth(), then.getDate())) / 86400000)
        return days <= 0 ? Tr.t("Today") : days === 1 ? Tr.t("Yesterday") : days < 7 ? Tr.t("%1 days ago").arg(days)
               : then.toLocaleDateString(Qt.locale(), Locale.ShortFormat)
    }
    // ArmadaLive counts the sessions it saw; Steam counts every device the account played on, ES-DE its own starts: the larger wins
    readonly property int played: Math.max(d.total || 0, d.steamTotal || 0)
    readonly property int started: Math.max(d.plays || 0, d.esPlays || 0)
    readonly property int last: Math.max(d.last || 0, d.steamLast || 0, d.esLast || 0)
    property bool more: false
    property string shown: ""       // a screenshot, full screen

    Column {
        id: col
        x: page.m; y: page.m
        width: page.width - 2 * page.m
        spacing: 14

        Row {
            width: parent.width
            spacing: 14
            Rectangle {
                id: coverBox
                visible: !!page.d.cover
                width: 118; height: 166
                radius: Theme.radius
                color: Theme.circle
                clip: true
                Image { anchors.fill: parent; source: page.d.cover || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 236 }
            }
            Column {
                width: parent.width - (page.d.cover ? coverBox.width + 14 : 0)
                spacing: 6
                Text { width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight; color: Theme.text; font.pixelSize: 24; font.weight: Font.DemiBold; text: page.d.name || page.s.title || "" }
                Text {
                    visible: text !== ""
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: Theme.muted
                    font.pixelSize: 14
                    text: [page.d.genre, page.d.developer, page.d.year, page.d.players ? page.d.players + " " + Tr.t("players") : ""].filter(x => !!x).join("  ·  ")
                }
                Text { visible: page.d.rating > 0; color: Theme.accent; font.pixelSize: 17; text: page.stars(page.d.rating) + "  " + page.d.rating }
                Flow {
                    width: parent.width
                    spacing: 8
                    PillButton {
                        label: (page.d.favorite ? "♥ " : "♡ ") + Tr.t("Favorite")
                        primary: page.d.favorite === true
                        onClicked: history.toggleFavorite(page.s.key || "", page.s.title || "", page.s.system || "", page.s.path || "")
                    }
                    PillButton { label: Tr.t("Guides"); onClicked: Nav.go = "guide" }
                    PillButton { visible: (page.s.manual || "") !== ""; label: Tr.t("Manual"); onClicked: Nav.go = "manual" }
                }
            }
        }

        Rectangle {
            width: parent.width
            height: 76
            radius: Theme.radius
            color: Theme.card
            border.width: Theme.borderW
            border.color: Theme.border
            Row {
                anchors.fill: parent
                Repeater {
                    model: [
                        { k: Tr.t("Played"), v: page.span(page.played) },
                        { k: Tr.t("Started"), v: page.started + "×" },
                        { k: Tr.t("Last played"), v: page.when(page.last) }
                    ]
                    delegate: Column {
                        width: parent.width / 3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; color: Theme.text; font.pixelSize: 20; font.weight: Font.Medium; text: modelData.v }
                        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; color: Theme.muted; font.pixelSize: 12; text: modelData.k }
                    }
                }
            }
        }

        // Steam's achievements: how far, the latest one, and the three most players have that are still missing
        Rectangle {
            visible: (page.d.achievements || 0) > 0
            width: parent.width
            height: visible ? ach.height + 24 : 0
            radius: Theme.radius
            color: Theme.card
            border.width: Theme.borderW
            border.color: Theme.border
            Column {
                id: ach
                x: 12; y: 12
                width: parent.width - 24
                spacing: 8
                Item {
                    width: parent.width
                    height: 22
                    Text { color: Theme.text; font.pixelSize: 16; font.weight: Font.Medium; text: Tr.t("Achievements") }
                    Text {
                        anchors.right: parent.right
                        color: Theme.muted
                        font.pixelSize: 15
                        text: (page.d.achieved || 0) + " / " + (page.d.achievements || 0) + "  ·  " + Math.round(100 * (page.d.achieved || 0) / Math.max(1, page.d.achievements || 0)) + " %"
                    }
                }
                Rectangle {
                    width: parent.width
                    height: 8
                    radius: 4
                    color: Theme.circle
                    Rectangle { height: parent.height; radius: 4; color: Theme.accent; width: parent.width * Math.min(1, (page.d.achieved || 0) / Math.max(1, page.d.achievements || 0)) }
                }
                Text {
                    visible: !!(page.d.latestAchievement || {}).name
                    width: parent.width
                    elide: Text.ElideRight
                    color: Theme.muted
                    font.pixelSize: 13
                    text: Tr.t("Latest") + ": " + ((page.d.latestAchievement || {}).name || "") + ((page.d.latestAchievement || {}).unlocked ? "  ·  " + page.when((page.d.latestAchievement || {}).unlocked) : "")
                }
                Text { visible: (page.d.nextAchievements || []).length > 0; color: Theme.muted; font.pixelSize: 13; text: Tr.t("Up next (most players have these)") }
                Repeater {
                    model: page.d.nextAchievements || []
                    delegate: Item {
                        width: ach.width
                        height: Math.max(44, achText.height)
                        Rectangle {
                            id: achIcon
                            width: 44; height: 44
                            radius: 8
                            color: Theme.circle
                            clip: true
                            Image { anchors.fill: parent; source: modelData.icon || ""; asynchronous: true; sourceSize.width: 88; opacity: 0.55 }
                        }
                        Column {
                            id: achText
                            anchors { left: achIcon.right; leftMargin: 10; right: achPct.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                            Text { width: parent.width; elide: Text.ElideRight; color: Theme.text; font.pixelSize: 14; font.weight: Font.Medium; text: modelData.hidden ? Tr.t("Hidden achievement") : modelData.name }
                            Text { visible: text !== ""; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 12; text: modelData.desc || "" }
                        }
                        Text { id: achPct; anchors { right: parent.right; verticalCenter: parent.verticalCenter } color: Theme.muted; font.pixelSize: 13; text: modelData.percent + " %" }
                    }
                }
            }
        }

        Text {
            visible: !!page.d.desc
            width: parent.width
            wrapMode: Text.WordWrap
            color: Theme.text
            font.pixelSize: 15
            lineHeight: 1.15
            text: page.d.desc || ""
        }
        // Steam's long description, on request
        Text {
            visible: page.more && !!page.d.about
            width: parent.width
            wrapMode: Text.WordWrap
            textFormat: Text.RichText
            color: Theme.text
            linkColor: Theme.accent
            font.pixelSize: 14
            lineHeight: 1.15
            text: page.more ? (page.d.about || "") : ""
        }
        PillButton { visible: !!page.d.about; label: page.more ? Tr.t("Less") : Tr.t("More about the game"); onClicked: page.more = !page.more }
        Text {
            readonly property bool steamGame: /^steam\/\d+$/.test(page.s.key || "") && parseInt((page.s.key || "").slice(6)) < 2147483648
            visible: !page.d.desc
            width: parent.width
            wrapMode: Text.WordWrap
            color: Theme.muted
            font.pixelSize: 14
            text: page.d.loading ? Tr.t("Loading…")
                  : (steamGame ? Tr.t("Steam has not sent this game's data yet. It needs an internet connection and shows up here after a moment.")
                             : Tr.t("ES-DE has no description for this game. Scrape it there (media and metadata) and it shows up here."))
                  + "\n\n" + (page.s.system || "?") + "  ·  " + (page.s.path || page.s.key || "?")
        }
        Flow {
            width: parent.width
            spacing: 8
            Repeater {
                model: page.d.shots || []
                delegate: Rectangle {
                    width: (col.width - 8) / 2
                    height: width * 0.5625
                    radius: Theme.radius
                    color: Theme.circle
                    clip: true
                    Image { anchors.fill: parent; source: modelData; fillMode: Image.PreserveAspectCrop; asynchronous: true }
                    TapHandler { onTapped: page.shown = (page.d.bigShots || [])[index] || modelData }
                }
            }
        }
    }

    // a screenshot full screen; a tap puts it away
    interactive: shown === ""
    Rectangle {
        parent: page
        anchors.fill: parent
        z: 10
        visible: page.shown !== ""
        color: "black"
        Image { anchors.fill: parent; source: page.shown; fillMode: Image.PreserveAspectFit; asynchronous: true; sourceSize.width: 1920 }
        TapHandler { onTapped: page.shown = "" }
    }
}
