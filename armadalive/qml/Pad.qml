import QtQuick

// A trackpad: moves the pointer, a tap clicks, holding a moment before moving drags, a flick glides on. As `scroller` it turns the wheel instead.
Rectangle {
    id: pad
    signal used()
    property bool scroller: false
    property bool twoFingers: false     // two fingers scroll, a tap with two is a right click; for a page without a scroll pad
    property bool touched: false
    property bool pair: false           // the second finger has come down during this touch
    property real sx: 0
    property real sy: 0
    property real lx: 0
    property real ly: 0
    property real travel: 0
    property real wheel: 0
    property bool moved: false
    property bool dragging: false
    property real vx: 0
    property real vy: 0
    property real lastT: 0
    color: Theme.card
    radius: Theme.radius * 1.5
    border.width: 1
    border.color: tp.pressed || tp2.pressed ? Theme.accent : Theme.border
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height) * 0.72
        height: width
        radius: width / 2
        color: "transparent"
        border.width: 1
        border.color: Theme.border
    }
    function roll(dy) {
        wheel += dy
        while (Math.abs(wheel) > 26) { trackpad.scroll(wheel); trackpad.nudge(); wheel -= Math.sign(wheel) * 26 }
    }
    Timer {
        id: hold
        interval: 350
        onTriggered: if (!pad.moved && !pad.scroller) { pad.dragging = true; trackpad.button("left", true); trackpad.tick() }
    }
    MultiPointTouchArea {
        id: touch
        anchors.fill: parent
        maximumTouchPoints: pad.twoFingers ? 2 : 1
        touchPoints: [ TouchPoint { id: tp }, TouchPoint { id: tp2 } ]
        function middle() { return (tp.y + tp2.y) / 2 }
        onPressed: {
            pad.used()
            const two = tp.pressed && tp2.pressed
            if (two && pad.touched) {       // the second finger joins the first
                hold.stop()
                if (pad.dragging) trackpad.button("left", false)
                pad.pair = true
                pad.dragging = false
                pad.sy = pad.ly = middle(); pad.wheel = 0
                return
            }
            pad.touched = true
            pad.pair = two
            Gesture.hold(true)
            pad.sx = pad.lx = tp.x; pad.sy = pad.ly = tp.y; pad.travel = pad.wheel = 0
            pad.moved = pad.dragging = false
            pad.vx = pad.vy = 0; pad.lastT = Date.now()
            trackpad.stopGlide()
            if (two) pad.sy = pad.ly = middle()
            else hold.restart()
        }
        onUpdated: {
            if (pad.pair) {
                if (!tp.pressed || !tp2.pressed) return     // one finger has left: nothing moves until the other one has too
                const y = middle()
                if (Math.abs(y - pad.sy) > 8) pad.moved = true
                if (pad.moved) pad.roll(y - pad.ly)
                pad.ly = y
                return
            }
            const dx = tp.x - pad.lx, dy = tp.y - pad.ly
            pad.lx = tp.x; pad.ly = tp.y
            const now = Date.now(), dt = Math.max(1, now - pad.lastT)
            pad.lastT = now
            pad.vx = 0.6 * pad.vx + 0.4 * dx / dt * 1000; pad.vy = 0.6 * pad.vy + 0.4 * dy / dt * 1000
            if (!pad.moved && Math.hypot(tp.x - pad.sx, tp.y - pad.sy) > 8) { pad.moved = true; hold.stop() }
            if (!pad.moved && !pad.dragging) return
            if (pad.scroller) {
                pad.roll(dy)
            } else {
                trackpad.move(dx, dy)
                pad.travel += Math.hypot(dx, dy)   // a light tick every 40 px, like the detents of the Deck's pad
                if (pad.travel > 40) { pad.travel = 0; trackpad.nudge() }
            }
        }
        onReleased: {
            hold.stop()
            if (pad.pair) {
                if (tp.pressed || tp2.pressed) return
                if (!pad.moved) { trackpad.button("right", true); trackpad.button("right", false); trackpad.tick() }
            }
            else if (pad.dragging) trackpad.button("left", false)
            else if (pad.moved) { if (!pad.scroller && Date.now() - pad.lastT < 80) trackpad.fling(pad.vx, pad.vy) }
            else {   // a tap
                const which = pad.scroller ? "right" : "left"
                trackpad.button(which, true); trackpad.button(which, false); trackpad.tick()
            }
            pad.dragging = pad.touched = false
            Gesture.hold(false)
        }
        onCanceled: { hold.stop(); if (pad.dragging) trackpad.button("left", false); pad.dragging = pad.touched = false; Gesture.hold(false) }
    }
}
