import QtQuick
import QtQuick.Shapes

// A keyboard for the session on the top screen, with a trackpad in the corner. The keys, where they sit and what touches do is decided in
// keyboard.py; this page draws them and passes on every finger, so both use the same rectangles.
Item {
    id: page
    property bool presentationActive: true
    readonly property real sx: width / keyboard.layoutWidth
    readonly property real sy: height / keyboard.layoutHeight
    readonly property var popup: keyboard.popup
    readonly property bool pad: ui.state.keyboardPad !== false
    readonly property bool controller: keyboard.cursor !== ""      // it works the keys: then they say which button is which
    readonly property var buttons: ({ "key:14": "X", "footer:space": "Y", "key:28": "R2", "mod:shift": "L2", "key:105": "L1", "key:106": "R1" })
    readonly property bool swipe: ui.state.swipe !== false

    onSwipeChanged: keyboard.setSwipe(swipe)
    onPadChanged: keyboard.setPad(pad)
    onPresentationActiveChanged: if (!presentationActive) keyboard.reset()
    Component.onCompleted: { keyboard.setPad(pad); keyboard.setSwipe(swipe); keyboard.open() }
    Component.onDestruction: if (keyboard) keyboard.reset()
    Connections {
        target: keyboard
        function onMouse(which, down) { trackpad.button(which, down) }
        function onPadToggled() { ui.setKeyboardPad(!page.pad) }
        function onFelt() { trackpad.nudge() }
    }

    component Button: Rectangle {        // a button of the controller
        property alias name: label.text
        width: Math.max(height, label.implicitWidth + 8)
        height: 16
        radius: height / 2
        color: Theme.text
        Text {
            id: label
            anchors.centerIn: parent
            color: Theme.bg
            font.pixelSize: 11
            font.weight: Font.Bold
        }
    }

    Repeater {
        model: keyboard.keys
        Rectangle {
            id: key
            required property var modelData
            readonly property int mod: modelData.action === "modifier" ? keyboard.mods[modelData.value]
                                       : modelData.action === "caps" ? (keyboard.mods.shift === 2 ? 2 : 0) : 0
            readonly property bool down: keyboard.pressed.indexOf(modelData.id) >= 0
            readonly property bool lit: down || mod > 0 || modelData.accent
            readonly property bool special: modelData.action !== "text"
            readonly property color ink: lit ? Theme.accentText : Theme.text
            // Caps Lock changes letters only, Shift for one key the characters too
            readonly property string caption: {
                const shift = keyboard.mods.shift
                return shift === 1 || (shift === 2 && modelData.letter) ? modelData.shifted : modelData.label
            }
            // the finger hides the key: show it above, until a moment after the finger has left
            readonly property bool bubble: down && modelData.action === "text" && modelData.value !== " " && !page.popup.chars
            visible: modelData.action !== "mouse" || (keyboard.words.length === 0 && !page.controller)
            z: preview.visible ? 1 : 0
            x: modelData.x * page.sx
            y: modelData.y * page.sy
            width: modelData.w * page.sx
            height: modelData.h * page.sy
            radius: Math.min(Theme.radius, height * 0.3)
            color: lit ? Theme.accent : special ? Theme.card : Theme.circle
            opacity: modelData.accent && down ? 0.7 : 1
            border.width: pointed ? 3 : 1
            border.color: pointed ? (lit ? Theme.text : Theme.accent) : Theme.border
            readonly property bool pointed: keyboard.cursor === modelData.id       // the controller is on it
            Accessible.role: Accessible.Button
            Accessible.name: modelData.label || modelData.icon
            Icon {
                visible: key.modelData.icon !== ""
                anchors.centerIn: parent
                width: Math.min(parent.height * 0.5, parent.width * 0.6, 30)
                height: width
                name: key.modelData.icon
                color: key.modelData.action === "pad" && page.pad && !key.lit ? Theme.accent : key.ink
            }
            Text {
                visible: key.modelData.icon === ""
                anchors.centerIn: parent
                width: parent.width - 4
                horizontalAlignment: Text.AlignHCenter
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 8
                color: key.ink
                font.pixelSize: key.modelData.action === "text" && key.modelData.value !== " " ? Math.min(28, key.height * 0.5) : Math.min(17, key.height * 0.45)
                font.weight: Font.Medium
                text: key.modelData.value === " " || key.modelData.action === "mouse" ? Tr.t(key.modelData.label) : key.caption
            }
            Button {
                visible: page.controller && name !== ""
                anchors { top: parent.top; left: parent.left; margins: 4 }
                name: key.pointed ? "A" : page.buttons[key.modelData.id] || ""
            }
            Text {           // what holding the key types
                visible: text !== ""
                anchors { top: parent.top; right: parent.right; topMargin: 3; rightMargin: 7 }
                color: key.down ? key.ink : Theme.muted
                font.pixelSize: Math.min(12, key.height * 0.24)
                text: key.modelData.alternates.charAt(0)
            }
            Rectangle {
                id: preview
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.max(parent.width + 10, 54)
                height: Math.min(62, key.y + 2)
                y: -height + 2
                radius: key.radius
                color: Theme.accent
                border.width: 1
                border.color: Theme.bg
                opacity: 0
                visible: opacity > 0.01 && !page.popup.chars
                states: State { when: key.bubble; PropertyChanges { preview.opacity: 1 } }
                transitions: Transition { to: ""; SequentialAnimation { PauseAnimation { duration: 60 } NumberAnimation { property: "opacity"; duration: 90 } } }
                Text {
                    // the capital was typed, so it stays a capital while the bubble fades although Shift is off again
                    property string shown
                    readonly property string now: key.caption
                    onNowChanged: if (key.bubble || !preview.visible) shown = now
                    Component.onCompleted: shown = now
                    anchors.centerIn: parent
                    color: Theme.accentText
                    font.pixelSize: parent.height * 0.66
                    font.weight: Font.Medium
                    text: shown
                }
            }
            Rectangle {      // locked by a double tap
                visible: key.mod === 2
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 5 }
                width: parent.width * 0.35; height: 3; radius: 1.5
                color: key.ink
            }
        }
    }

    // other words the last swipe may have meant, in place of the mouse buttons until something else is typed
    Repeater {
        model: keyboard.words
        Rectangle {
            id: word
            required property var modelData
            readonly property bool down: keyboard.pressed.indexOf(modelData.id) >= 0
            readonly property bool pointed: keyboard.cursor === modelData.id
            x: modelData.x * page.sx
            y: modelData.y * page.sy
            width: modelData.w * page.sx
            height: modelData.h * page.sy
            radius: Math.min(Theme.radius, height * 0.3)
            color: down ? Theme.accent : Theme.circle
            border.width: pointed ? 3 : 1
            border.color: down && pointed ? Theme.text : Theme.accent
            Accessible.role: Accessible.Button
            Accessible.name: modelData.label
            Text {
                anchors.centerIn: parent
                width: parent.width - 8
                horizontalAlignment: Text.AlignHCenter
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 8
                color: word.down ? Theme.accentText : Theme.text
                font.pixelSize: Math.min(19, parent.height * 0.5)
                font.weight: Font.Medium
                text: word.modelData.label
            }
        }
    }

    // the buttons that have no key of their own
    Row {
        id: legend
        readonly property real room: { const keys = keyboard.keys.filter(k => k.action === "mouse"); const last = keys[keys.length - 1]; return (last.x + last.w) * page.sx }
        readonly property real high: keyboard.keys[0].h * page.sy
        visible: page.controller && keyboard.words.length === 0
        x: Math.max(0, (room - width * scale) / 2)
        y: (high - height) / 2
        transformOrigin: Item.Left
        scale: Math.min(1, room / Math.max(1, width))
        spacing: 12
        Repeater {
            model: [{ names: ["B"], does: Tr.t("Close") }, { names: ["L1", "R1"], does: Tr.t("Text cursor") }, { names: ["A"], does: Tr.t("Hold: more") }]
            Row {
                id: hint
                required property var modelData
                spacing: 4
                Repeater {
                    model: hint.modelData.names
                    Button { required property string modelData; name: modelData; anchors.verticalCenter: parent.verticalCenter }
                }
                Text { anchors.verticalCenter: parent.verticalCenter; color: Theme.text; font.pixelSize: 13; text: hint.modelData.does }
            }
        }
    }

    // the way of a swipe
    Shape {
        anchors.fill: parent
        visible: keyboard.trail.length > 2
        ShapePath {
            strokeColor: Theme.accent
            strokeWidth: 6
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathPolyline {
                path: {
                    const way = keyboard.trail, points = []
                    for (let i = 0; i < way.length; i += 2) points.push(Qt.point(way[i] * page.sx, way[i + 1] * page.sy))
                    return points
                }
            }
        }
    }

    MultiPointTouchArea {
        anchors.fill: parent
        maximumTouchPoints: 10
        onPressed: points => { for (const p of points) if (keyboard.down(p.pointId, p.x / page.sx, p.y / page.sy)) trackpad.tick() }
        onUpdated: points => { for (const p of points) keyboard.move(p.pointId, p.x / page.sx, p.y / page.sy) }
        onReleased: points => { for (const p of points) keyboard.up(p.pointId) }
        onCanceled: points => { for (const p of points) keyboard.cancel(p.pointId) }
    }

    Pad {
        visible: page.pad
        twoFingers: true
        onUsed: keyboard.textCursorMoved()      // a click may put the text cursor elsewhere
        x: keyboard.padX * page.sx
        y: keyboard.padY * page.sy
        width: page.width - x
        height: page.height - y
    }

    // the characters behind a held key: slide to one and lift
    Rectangle {
        visible: !!page.popup.chars
        z: 2
        x: (page.popup.x || 0) * page.sx - 4
        y: (page.popup.y || 0) * page.sy
        width: (page.popup.w || 0) * page.sx + 8
        height: (page.popup.h || 0) * page.sy
        radius: Math.min(Theme.radius, height * 0.3)
        color: Theme.card
        border.width: 2
        border.color: Theme.accent
        Row {
            anchors { fill: parent; margins: 4 }
            Repeater {
                model: page.popup.chars || []
                Rectangle {
                    required property int index
                    required property string modelData
                    readonly property bool picked: index === page.popup.selected
                    width: parent.width / page.popup.chars.length
                    height: parent.height
                    radius: Math.min(Theme.radius, height * 0.3)
                    color: picked ? Theme.accent : "transparent"
                    Text {
                        anchors.centerIn: parent
                        color: parent.picked ? Theme.accentText : Theme.text
                        font.pixelSize: Math.min(28, parent.height * 0.65)
                        font.weight: Font.Medium
                        text: parent.modelData
                    }
                }
            }
        }
    }

    Text {
        visible: text !== ""
        anchors.centerIn: parent
        width: parent.width - 28
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Theme.hot
        font.pixelSize: 16
        text: keyboard.error || trackpad.error
    }
}
