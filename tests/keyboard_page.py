"""Fingers on the Keyboard page, in a process of its own because it needs a QGuiApplication. Run by test_keyboard.py."""
import sys

from armadalive import keyboard as kb, keyboard_layout as layout
from armadalive.trackpad import EV_KEY


class Device:
    def __init__(self):
        self.events = []

    def emit(self, kind, code, value):
        assert kind == EV_KEY
        self.events.append((code, value))

    def sync(self):
        pass

    def close(self):
        pass


def strokes(events):
    """What the events type: one entry per key that is not a modifier, with the modifiers held at that moment."""
    down, out = [], []
    for code, value in events:
        if value:
            assert code not in down, "pressed twice"
            if code not in layout.MODIFIERS.values():
                out.append((code, tuple(down)))
            down.append(code)
        else:
            down.remove(code)
    assert not down, f"still held: {down}"
    return out


def exercise():
    from pathlib import Path
    from PySide6.QtCore import QObject, QPoint, QUrl, Property, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest

    class Ui(QObject):
        changed = Signal()
        pad = True
        state = Property("QVariantMap", lambda self: {"keyboardPad": self.pad}, notify=changed)

        @Slot(bool)
        def setKeyboardPad(self, on):
            self.pad = on
            self.changed.emit()

    class Pad(QObject):
        changed = Signal()
        error = Property(str, lambda self: "", notify=changed)

        def __init__(self):
            super().__init__()
            self.log = []

        @Slot(str, bool)
        def button(self, which, down): self.log.append((which, down))
        @Slot(float, float)
        def move(self, dx, dy): self.log.append("move")
        @Slot(float)
        def scroll(self, dy): self.log.append("scroll")
        @Slot(float, float)
        def fling(self, dx, dy): pass
        @Slot()
        def tick(self): pass
        @Slot()
        def nudge(self): pass
        @Slot()
        def stopGlide(self): pass

    app = QGuiApplication([])
    keyboard, pad, look, device = kb.Keyboard(), Pad(), Ui(), Device()
    keyboard._device = device
    view = QQuickView()
    for name, obj in dict(keyboard=keyboard, trackpad=pad, ui=look).items():
        view.rootContext().setContextProperty(name, obj)
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.setColor("#101014")          # the app's own background is not part of the page
    view.resize(596, 386)
    view.setSource(QUrl.fromLocalFile(str(Path(kb.__file__).parent / "qml" / "Keyboard.qml")))
    assert view.status() == QQuickView.Status.Ready, view.errors()
    view.show()
    view.requestActivate()
    assert QTest.qWaitForWindowActive(view)

    def at(ident):
        key = next(k for k in keyboard.keys if k["id"] == ident)
        return QPoint(round((key["x"] + key["w"] / 2) * 596 / layout.WIDTH), round((key["y"] + key["h"] / 2) * 386 / layout.HEIGHT))

    finger = QTest.createTouchDevice()
    touch = lambda: QTest.touchEvent(view, finger)      # noqa: E731 (a finger that lies still is moved to where it is: stationary() forgets its place)
    spot = QPoint(480, 320)
    touch().press(0, at("char:t")).commit()             # two thumbs, overlapping
    touch().move(0, at("char:t")).press(1, at("char:o")).commit()
    touch().release(0, at("char:t")).move(1, at("char:o")).commit()
    touch().release(1, at("char:o")).commit()
    QTest.qWait(150)
    assert strokes(device.events) == [(20, ()), (24, ())], device.events
    assert pad.log == [], pad.log

    device.events.clear()
    touch().press(0, at("char:t")).commit()             # a slide to the key that was meant
    touch().move(0, at("char:y")).commit()
    QTest.qWait(50)
    if len(sys.argv) > 1:       # a directory: save what it looks like
        view.grabWindow().save(sys.argv[1] + "/bubble.png")
    touch().release(0, at("char:y")).commit()
    touch().press(0, at("char:k")).commit()             # holding a key shows what is behind it
    QTest.qWait(kb.LONG_PRESS + 100)
    if len(sys.argv) > 1:
        view.grabWindow().save(sys.argv[1] + "/popup.png")
    touch().release(0, at("char:k")).commit()
    QTest.qWait(60)
    assert strokes(device.events) == [(21, ()), (10, (42,))], device.events

    device.events.clear()
    touch().press(0, at("char:h")).commit()             # a word in one go
    for a, b in zip("hell", "ello"):
        for i in range(1, 9):
            touch().move(0, at("char:" + a) + (at("char:" + b) - at("char:" + a)) * i / 8).commit()
            QTest.qWait(17)
    assert keyboard.trail
    if len(sys.argv) > 1:
        view.grabWindow().save(sys.argv[1] + "/trail.png")
    touch().release(0, at("char:o")).commit()
    QTest.qWait(400)
    assert [code for code, _ in strokes(device.events)] == [35, 18, 38, 38, 24], device.events
    assert keyboard.words
    keyboard.setPadKeys(True)
    if len(sys.argv) > 1:
        QTest.qWait(150)
        view.grabWindow().save(sys.argv[1] + "/words.png")
        keyboard.textCursorMoved()
        QTest.qWait(50)
        view.grabWindow().save(sys.argv[1] + "/buttons.png")
    keyboard.setPadKeys(False)

    touch().press(0, spot).commit()                     # a tap on the trackpad clicks and types nothing
    touch().release(0, spot).commit()
    assert pad.log == [("left", True), ("left", False)], pad.log
    assert not keyboard.words                           # the text cursor may be elsewhere now
    pad.log.clear()

    touch().press(0, spot).commit()                     # two fingers scroll, and do not move the pointer
    touch().move(0, spot).press(1, spot + QPoint(40, 0)).commit()
    for dy in (15, 30, 45, 60):
        touch().move(0, spot - QPoint(0, dy)).move(1, spot + QPoint(40, -dy)).commit()
    touch().release(0, spot - QPoint(0, 60)).move(1, spot + QPoint(40, -60)).commit()
    touch().release(1, spot + QPoint(40, -60)).commit()
    assert pad.log and set(pad.log) == {"scroll"}, pad.log
    pad.log.clear()

    touch().press(0, spot).press(1, spot + QPoint(40, 0)).commit()      # a tap with two is a right click
    touch().release(0, spot).release(1, spot + QPoint(40, 0)).commit()
    assert pad.log == [("right", True), ("right", False)], pad.log
    pad.log.clear()

    touch().press(0, at("mouse:left")).commit()         # hold the button with one thumb, drag with the other
    touch().move(0, at("mouse:left")).press(1, spot).commit()
    touch().move(0, at("mouse:left")).move(1, spot + QPoint(20, 0)).commit()
    touch().move(0, at("mouse:left")).move(1, spot + QPoint(40, 0)).commit()
    QTest.qWait(50)                                     # moves are delivered with the next frame
    assert pad.log[0] == ("left", True) and "move" in pad.log and ("left", False) not in pad.log, pad.log
    touch().release(0, at("mouse:left")).release(1, spot + QPoint(40, 0)).commit()
    assert ("left", False) in pad.log, pad.log

    touch().press(0, at("header:pad")).commit()         # the keys take the corner over
    touch().release(0, at("header:pad")).commit()
    assert look.pad is False and max(k["x"] + k["w"] for k in keyboard.keys if k["y"] > layout.FOOTER) > layout.PAD_X
    device.events.clear()
    touch().press(0, at("footer:slash")).commit()
    touch().release(0, at("footer:slash")).commit()
    QTest.qWait(60)
    assert strokes(device.events) == [(53, ())], device.events
    view.setSource(QUrl())
    app.processEvents()


if __name__ == "__main__":
    exercise()
