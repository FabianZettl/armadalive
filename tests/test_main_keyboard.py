"""Exercise navigation, modal input and presentation in the complete Main window."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


class MainKeyboard(unittest.TestCase):
    def test_reveals_navigation_and_contains_and_restores_password_focus(self):
        self.exercise_cases("chrome", "password", "covered")

    def test_touch_navigation_and_blanking(self):
        self.exercise_cases("touch")

    def test_the_keyboard_page_opens_when_steam_asks_for_a_keyboard(self):
        self.exercise_cases("steam")

    def test_presentation_follows_visibility_and_blanking(self):
        self.exercise_cases("presentation")

    def test_the_bar_stays_while_the_app_grid_is_shown(self):
        self.exercise_cases("grid")


    def test_ayn_press_brings_a_dark_bottom_panel_back_first(self):
        self.exercise_cases("ayn")

    def test_ayn_press_comes_up_over_a_dual_screen_app(self):
        self.exercise_cases("dualscreen")

    def exercise_cases(self, *cases):
        for case in cases:
            with self.subTest(case=case):
                result = subprocess.run(
                    [sys.executable, "-m", "tests.test_main_keyboard", case],
                    env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), capture_output=True,
                    text=True, timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def exercise(case):
    import time

    from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Property, Qt, QUrl, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest

    class Backend(QObject):
        changed = Signal()
        selection = Signal()
        seen = Signal()
        begun = Signal()
        switched = Signal()
        pressed = Signal()
        released = Signal()
        longPressed = Signal()
        notice = Signal(str, str)
        alert = Signal(int, str)
        catalogChanged = Signal()
        asked = Signal()
        closed = Signal()
        mouse = Signal(str, bool)
        padToggled = Signal()
        felt = Signal()
        openChanged = Signal()
        input = Signal(str, bool)
        waiting = False

        @Property(bool, notify=openChanged)
        def open(self):
            return self.waiting

        def wait(self, on):
            self.waiting = on
            self.openChanged.emit()

        @Slot(bool)
        def setWanted(self, on):
            self.commands.append(on)

        def __init__(self, value):
            super().__init__()
            self.value = value
            self.commands = []
            self.requests = []
            self.watched = False

        @Property("QVariantMap", notify=changed)
        def state(self):
            return self.value

        @Property("QVariantMap", constant=True)
        def pending(self):
            return {}

        @Property("QVariantMap", constant=True)
        def data(self):
            return {}

        @Property("QVariantList", constant=True)
        def checks(self):
            return []

        @Property("QVariantList", constant=True)
        def slots(self):
            return []

        @Property("QVariantMap", constant=True)
        def stats(self):
            return {"battery": 50, "charging": False, "eta": 0}

        @Property(str, constant=True)
        def error(self):
            return ""

        @Property(bool, constant=True)
        def trackball(self):
            return True

        @Property(str, constant=True)
        def color(self):
            return ""

        @Slot(str)
        def applyFont(self, _):
            pass

        @Slot(str, bool)
        def request(self, source, active):
            self.requests.append((source, active))

        @Slot(bool)
        def setActive(self, on):
            self.requests.append(on)

        @Slot(QObject)
        def watch(self, _):
            self.watched = True

        @Slot(bool)
        def setBlocked(self, on):
            self.commands.append(on)

        keyboardChecked = Signal(bool)
        keyboardUp = False

        @Slot()
        def checkKeyboard(self):
            self.keyboardChecked.emit(self.keyboardUp)

        @Slot()
        def standAside(self):
            self.commands.append("aside")

        @Slot()
        def activate(self):
            pass

        @Slot(str, str)
        def run(self, action, password):
            self.commands.append((action, password))

    class BottomScreen(QObject):
        dark = False
        asked = 0

        @Slot(result=bool)
        def recover(self):
            self.asked += 1
            return self.dark

    class OuterLayer(QObject):
        changed = Signal()
        state = (False, False)          # covered, lifted

        @Property(bool, notify=changed)
        def covered(self):
            return self.state[0]

        @Property(bool, notify=changed)
        def lifted(self):
            return self.state[1]

        def set(self, covered, lifted):
            self.state = covered, lifted
            self.changed.emit()

        @Slot()
        def lift(self):
            if self.covered:
                self.set(False, True)

        @Slot()
        def drop(self):
            self.set(True, False)

    class Shell(Backend):
        @Slot(result=bool)
        def hasKwin(self):
            return False

        @Slot()
        def activate(self):
            pass

    class Panel(QObject):
        changed = Signal()
        lit = True

        @Property(bool, notify=changed)
        def on(self):
            return self.lit

        def set(self, on):
            self.lit = on
            self.changed.emit()

    app = QGuiApplication(["armadalive", "--windowed"])
    engine = QQmlEngine()
    backends = {
        "ui": Backend({"onboarded": True, "lang": "en", "apps": False, "dim": False, "theme": "follow"}),
        "nowPlaying": Backend({"kind": "game", "title": "Test", "manual": "", "logo": "", "fanart": ""}),
        "closer": Backend({"phase": ""}),
        "admin": Backend({"message": ""}),
        "ludo": Backend({"phase": "", "title": ""}),
    }
    for name in ("activity", "apps", "artwork", "ayn", "battery", "controls", "emulatorControl", "health",
                 "media", "onboarding", "padKeys", "rules", "settings", "steamAccent", "steamKeyboard", "steamuMode", "steamShortcuts", "system", "tasks",
                 "thermal", "trackpad", "updater"):
        backends[name] = Backend({})
    from armadalive.keyboard import Keyboard

    backends["shell"] = Shell({})
    backends["panel"] = Panel()
    backends["keyboard"] = Keyboard()
    backends["keyboard"]._device = object()      # never a real one in a test
    backends["bottomScreen"] = BottomScreen()
    backends["outerLayer"] = OuterLayer()
    for name, backend in backends.items():
        engine.rootContext().setContextProperty(name, backend)
    from armadalive.controls_layout import ControlsLayout

    layout = ControlsLayout()
    engine.rootContext().setContextProperty("layout", layout)
    file = Path(__file__).resolve().parents[1] / "armadalive" / "qml" / "Main.qml"
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(file)))
    assert component.isReady(), component.errorString()
    window = component.create()
    assert QTest.qWaitForWindowActive(window)

    def wait_for(predicate):
        deadline = time.monotonic() + 2
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert predicate(), (case, window.property("page"), focus_label())

    def focus_label():
        item = window.activeFocusItem()
        return item.property("label") if item is not None else None

    def navigate_to(label):
        for _ in range(12):
            if focus_label() == label:
                return window.activeFocusItem()
            QTest.keyClick(window, Qt.Key.Key_Tab)
        raise AssertionError(f"Tab could not reach {label}")

    def items(parent):
        for child in parent.childItems():
            yield child
            yield from items(child)

    def on_screen(item):
        y = item.mapToScene(QPointF()).y()
        return -0.01 <= y and y + item.height() <= window.height() + 0.01

    def center(item):
        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()

    def tap(finger, point):
        touch = QTest.touchEvent(window, finger, False)
        touch.press(0, point).commit()
        QTest.qWait(20)
        touch.release(0, point).commit()
        QTest.qWait(20)

    def swipe(finger, start, end):
        touch = QTest.touchEvent(window, finger, False)
        touch.press(0, start).commit()
        for step in range(1, 5):
            touch.move(0, start + (end - start) * step / 4).commit()
            QTest.qWait(20)
        touch.release(0, end).commit()

    controls = next(item for item in items(window.contentItem()) if item.property("label") == "Controls")
    if case == "ayn":
        ayn, bottom = backends["ayn"], backends["bottomScreen"]
        bottom.dark = True                      # the panel is dark: the press only brings it back
        window.showMinimized()
        QTest.qWait(50)
        ayn.pressed.emit()
        ayn.longPressed.emit()                  # and holding on does not turn this app's screen off either
        ayn.released.emit()
        QTest.qWait(50)
        assert bottom.asked == 1
        assert window.visibility() == window.Visibility.Minimized and not window.property("blanked")
        bottom.dark = False                     # lit: the press does what it always did
        ayn.pressed.emit()
        QTest.qWait(50)
        assert bottom.asked == 2 and window.visibility() != window.Visibility.Minimized
    elif case == "dualscreen":
        ayn, outer = backends["ayn"], backends["outerLayer"]
        outer.set(True, False)                  # a dual-screen app covers Plasma: the press comes up over it, the next one goes back
        assert not window.property("presentationActive")
        ayn.pressed.emit()
        ayn.released.emit()
        assert outer.lifted and window.property("presentationActive")
        window.setProperty("pressWasFront", True)       # what a press in front sets; this test has no KWin
        ayn.released.emit()
        assert outer.covered and window.visibility() != window.Visibility.Minimized, "the app shows again; the window stays for next time"
        outer.set(False, False)                 # no such app: the window itself goes away
        window.setProperty("pressWasFront", True)
        ayn.released.emit()
        assert window.visibility() == window.Visibility.Minimized
    elif case == "presentation":
        bar = [page["id"] for page in window.property("pages").toVariant()]
        assert bar == ["now", "controls", "keyboard", "system"], bar      # Apps is switched off in this test
        loaded = next(item for item in items(window.contentItem()) if item.property("presentationActive") is True)
        artwork = backends["artwork"]
        assert backends["activity"].watched
        assert artwork.requests[-1] == ("", True)
        window.setProperty("blanked", True)
        assert not loaded.property("presentationActive")
        assert artwork.requests[-1] == ("", False)
        window.setProperty("blanked", False)
        assert loaded.property("presentationActive")
        assert artwork.requests[-1] == ("", True)
        window.showMinimized()
        assert not loaded.property("presentationActive")
        assert artwork.requests[-1] == ("", False)
        window.showNormal()
        assert loaded.property("presentationActive")
        assert artwork.requests[-1] == ("", True)
        # the status readers rest on a dimmed screen, the page itself stays presented (what shows is kept)
        assert window.property("readersActive")
        window.setProperty("dimmed", True)
        assert not window.property("readersActive") and loaded.property("presentationActive")
        window.setProperty("dimmed", False)
        assert window.property("readersActive")
        window.setProperty("blanked", True)
        assert not window.property("readersActive")
        window.setProperty("blanked", False)
        # "Accent from Steam" reads Steam only while shown, and never for "Follow game", which makes its own palette
        steam_accent, ui = backends["steamAccent"], backends["ui"]
        assert True not in steam_accent.requests
        ui.value = dict(ui.value, theme="stock", steamAccent=True)
        ui.changed.emit()
        assert steam_accent.requests[-1] is True
        window.setProperty("blanked", True)
        assert steam_accent.requests[-1] is False
        window.setProperty("blanked", False)
        assert steam_accent.requests[-1] is True
        ui.value = dict(ui.value, steamAccent=False)
        ui.changed.emit()
        assert steam_accent.requests[-1] is False
    elif case == "steam":
        steam = backends["steamKeyboard"]
        assert steam.commands == [False], steam.commands        # an ordinary window on the desktop leaves Steam alone
        window.setProperty("blanked", True)
        steam.asked.emit()
        assert window.property("page") == "keyboard" and not window.property("blanked")
        wait_for(lambda: window.property("keyboardInView"))
        assert steam.commands == [False, True], steam.commands
        QTest.qWait(2700)
        assert "aside" not in steam.commands
        steam.closed.emit()                                     # back to the page and the dark screen from before
        assert window.property("page") == "now" and window.property("blanked")
        window.setProperty("blanked", False)
        window.setProperty("page", "controls")
        steam.asked.emit()
        wait_for(lambda: window.property("keyboardInView"))
        steam.asked.emit()                                      # another field: still the page from before
        steam.closed.emit()
        assert window.property("page") == "controls" and not window.property("blanked")
        QTest.qWait(2700)
        assert "aside" not in steam.commands                    # it was there, however short
        steam.asked.emit()
        window.setProperty("page", "system")                    # the user went elsewhere: stay there
        window.setProperty("page", "keyboard")
        steam.closed.emit()
        assert window.property("page") == "keyboard"
        pad = backends["padKeys"].commands                      # the controller belongs to the game, also with the page in view ...
        wait_for(lambda: window.property("keyboardInView"))
        assert True not in pad, pad
        window.setProperty("page", "controls")
        steam.wait(True)                                        # ... and also with a text field that waits elsewhere
        assert True not in pad, pad
        steam.asked.emit()
        wait_for(lambda: window.property("keyboardInView"))
        assert pad[-1] is True, pad
        backends["keyboard"].dismissed.emit()                   # B: given back, and the page from before
        assert pad[-1] is False and window.property("page") == "controls", pad
        window.setProperty("page", "keyboard")                  # still the same text field
        wait_for(lambda: window.property("keyboardInView"))
        assert pad[-1] is False, pad
        steam.asked.emit()                                      # the next one
        assert pad[-1] is True, pad
        window.setProperty("blanked", True)
        assert pad[-1] is False, pad
        window.setProperty("blanked", False)
        wait_for(lambda: pad[-1] is True)
        steam.wait(False)
        assert pad[-1] is False, pad
        window.setProperty("page", "controls")                  # the small keyboard of the bottom screen is up: only that one
        backends["shell"].keyboardUp = True
        steam.asked.emit()
        QTest.qWait(900)
        assert window.property("page") == "controls"
        backends["shell"].keyboardUp = False                    # it is gone and Steam still waits
        wait_for(lambda: window.property("keyboardInView"))
        steam.closed.emit()
        assert window.property("page") == "controls"
        backends["shell"].keyboardUp = True
        steam.asked.emit()
        steam.closed.emit()                                     # Steam is done before the small one is
        backends["shell"].keyboardUp = False
        QTest.qWait(900)
        assert window.property("page") == "controls"
        from PySide6.QtCore import QPoint

        maker = QQmlComponent(engine)                           # typing in a field: a touch beside it ends that, one on it does not
        maker.setData(b"import QtQuick\nTextInput { property int taps: 0; x: 100; y: 100; z: 99; width: 200; height: 30\n"
                      b"Item { parent: field.parent; z: 99; x: 100; y: 200; width: 200; height: 100; MouseArea { anchors.fill: parent; onClicked: field.taps++ } }\n"
                      b"id: field }", QUrl())
        field = maker.create()
        assert field, maker.errorString()
        field.setParentItem(window.contentItem())
        finger = QTest.createTouchDevice()

        def tap(x, y, dy=0):
            QTest.touchEvent(window, finger).press(0, QPoint(x, y), window)
            QTest.qWait(50)
            assert field.hasActiveFocus()                       # not before the finger is up
            if dy:
                QTest.touchEvent(window, finger).move(0, QPoint(x, y + dy), window)
                QTest.qWait(50)
            QTest.touchEvent(window, finger).release(0, QPoint(x, y + dy), window)
            QTest.qWait(50)

        field.forceActiveFocus()
        tap(150, 110)
        assert field.hasActiveFocus()
        tap(150, 250)
        assert not field.hasActiveFocus() and field.property("taps") == 1, (field.hasActiveFocus(), field.property("taps"))       # and what was touched got the tap
        field.forceActiveFocus()
        tap(150, 450, -60)
        assert not field.hasActiveFocus()
        field.setParentItem(None)
        field.deleteLater()
        window.setProperty("page", "keyboard")
        steam.asked.emit()                                      # opened by the user, not by Steam: it stays
        steam.closed.emit()
        assert window.property("page") == "keyboard"
        window.setProperty("page", "system")
        assert steam.commands[-1] is False
        window.setProperty("askDemo", "helper")                 # the password prompt stays, and Steam gets its own keyboard
        steam.asked.emit()
        assert window.property("page") == "system"
        QTest.qWait(2700)
        assert steam.commands[-1] == "aside"
        window.setProperty("askDemo", "")
        panel = backends["panel"]                               # the bottom panel is dark: nothing here can be seen
        panel.set(False)
        steam.asked.emit()
        QTest.qWait(300)
        assert window.property("page") == "system"
        window.setProperty("page", "keyboard")                  # not even this page holds Steam's keyboard back
        QTest.qWait(100)
        assert not window.property("keyboardInView") and steam.commands[-1] in (False, "aside"), steam.commands[-3:]
        panel.set(True)                                         # lit again: as before
        wait_for(lambda: window.property("keyboardInView"))
        assert steam.commands[-1] is True
        window.setProperty("page", "system")
        backends["ui"].value["steamKeyboard"] = False
        backends["ui"].changed.emit()
        steam.asked.emit()
        assert window.property("page") == "system"
    elif case == "touch":
        finger = QTest.createTouchDevice()
        window.setProperty("peek", False)
        wait_for(lambda: not on_screen(controls))
        swipe(finger, QPoint(300, 320), QPoint(300, 190))
        wait_for(lambda: window.property("chrome") and on_screen(controls))
        assert focus_label() != "Controls"
        swipe(finger, QPoint(300, 190), QPoint(300, 320))
        wait_for(lambda: not window.property("chrome") and not on_screen(controls))
        swipe(finger, QPoint(300, 320), QPoint(300, 190))
        wait_for(lambda: window.property("chrome") and on_screen(controls))
        point = center(controls)
        tap(finger, point)
        assert window.property("page") == "controls"

        window.setProperty("blanked", True)
        QTest.qWait(50)
        touch = QTest.touchEvent(window, finger, False)
        touch.press(0, point).commit()
        QTest.qWait(app.styleHints().mousePressAndHoldInterval() + 50)
        touch.release(0, point).commit()
        assert not window.property("blanked") and window.property("page") == "controls"
    elif case == "grid":
        now = backends["nowPlaying"]
        window.setProperty("peek", False)
        wait_for(lambda: not on_screen(controls))
        now.value = dict(now.value, kind="idle")        # the game ends: the grid comes up, and the bar with it
        now.changed.emit()
        wait_for(lambda: on_screen(controls))
        window.setProperty("page", "system")
        window.setProperty("page", "now")
        QTest.qWait(3300)
        assert window.property("chrome") and on_screen(controls)
        finger = QTest.createTouchDevice()
        tap(finger, center(controls))
        assert window.property("page") == "controls"
        window.setProperty("page", "now")
        now.value = dict(now.value, kind="game")        # a game has the screen to itself again
        now.changed.emit()
        QTest.qWait(3300)
        assert not window.property("chrome")
    elif case == "chrome":
        window.setProperty("peek", False)
        wait_for(lambda: not on_screen(controls))
        assert not window.property("chrome")
        assert not controls.isEnabled(), "Offscreen navigation remained enabled"
        QTest.keyClick(window, Qt.Key.Key_Tab)
        wait_for(lambda: window.property("chrome") and focus_label() == "Game"
                 and on_screen(window.activeFocusItem()))
        QTest.qWait(3100)
        assert window.property("chrome") and focus_label() == "Game"
        window.setProperty("peek", False)
        wait_for(lambda: not on_screen(controls))
        QTest.keyClick(window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        wait_for(lambda: window.property("chrome") and focus_label() == "Game"
                 and on_screen(window.activeFocusItem()))
        assert on_screen(navigate_to("Controls"))
        QTest.keyClick(window, Qt.Key.Key_Return)
        assert window.property("page") == "controls"
    else:
        window.setProperty("peek", True)
        wait_for(lambda: controls.isEnabled() and on_screen(controls))
        assert navigate_to("Controls") == controls
        if case == "password":
            window.setProperty("askDemo", "helper")
            assert focus_label() == "Cancel", focus_label()
            assert not controls.isEnabled()
            for key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Tab):
                QTest.keyClick(window, key)
                assert focus_label() == "Cancel", focus_label()
            QTest.keyClick(window, Qt.Key.Key_Return)
            assert window.property("page") == "now"
            assert window.activeFocusItem() == controls
            assert backends["admin"].commands == []

            window.setProperty("askDemo", "")
            window.setProperty("askDemo", "helper")
            assert focus_label() == "Cancel"
            finger = QTest.createTouchDevice()
            swipe(finger, QPoint(390, 230), QPoint(240, 230))
            assert window.property("page") == "now", "Swipe escaped the password overlay"
            tap(finger, QPoint(31, 300))
            QTest.keyClick(window, Qt.Key.Key_Tab)
            assert focus_label() == "Confirm", focus_label()
            QTest.keyClick(window, Qt.Key.Key_Backtab)
            assert focus_label() == "Cancel", focus_label()
            QTest.keyClick(window, Qt.Key.Key_Tab)
            QTest.keyClick(window, Qt.Key.Key_Return)
            assert backends["admin"].commands == [("helper", "1")]
            assert window.activeFocusItem() == controls
        else:
            window.setProperty("blanked", True)
            assert not controls.isEnabled()
            QTest.keyClick(window, Qt.Key.Key_Tab)
            QTest.keyClick(window, Qt.Key.Key_Return)
            assert window.property("blanked") and window.property("page") == "now"

            window.setProperty("askDemo", "helper")
            QTest.keyClick(window, Qt.Key.Key_Tab)
            QTest.keyClick(window, Qt.Key.Key_Return)
            assert window.property("passwordOpen") and focus_label() not in ("Cancel", "Confirm")
            assert backends["admin"].commands == []
            window.setProperty("blanked", False)
            assert focus_label() == "Cancel"
            QTest.keyClick(window, Qt.Key.Key_Return)

            backends["ui"].value["onboarded"] = False
            backends["ui"].changed.emit()
            assert not controls.isEnabled()
            onboarding = window.findChild(QQuickItem, "onboarding")
            assert onboarding.isVisible() and onboarding.isEnabled()
            QTest.keyClick(window, Qt.Key.Key_Tab)
            assert focus_label() != "Controls"
            assert window.property("page") == "now"
    window.close()
    window.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    exercise(sys.argv[1])
