"""The tile pages on System follow the finger and glide to a page. Run by test_tile_pages in a process of its own."""
import os, unittest

from PySide6.QtCore import Property, QObject, QPoint, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6 import QtQuick  # noqa: F401 (the types of what QML returns)
from PySide6.QtTest import QTest

app = QGuiApplication([])

QML = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "armadalive", "qml")
STATS = dict(profile="Balanced", profiles=["Balanced"], temp=40, fanPwm=0, cpuGhz=1.0, cpuMaxGhz=3.0, cpu=10, gpuMhz=100, gpuMax=600,
             watts=3, ramUsed=4.0, ramTotal=16.0)


class TileStore(QObject):
    changed = Signal()

    @Property(list, notify=changed)
    def order(self):
        return []

    @Slot(list, result=list)
    def arrange(self, ids):
        return ids


class Swap(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.taps = 0

    @Property(bool, notify=changed)
    def available(self):
        return True

    @Property(bool, notify=changed)
    def swapped(self):
        return False

    @Slot()
    def toggle(self):
        self.taps += 1


class TilePages(unittest.TestCase):
    def setUp(self):
        self.engine, self.swap, self.store = QQmlEngine(), Swap(), TileStore()
        context = self.engine.rootContext()
        for name, value in dict(system=dict(stats=STATS), gamescope=dict(state=dict(hz=60, fps=60)), controls=dict(state={}),
                                settings=dict(data={}), rules=dict(state=dict(rules=[])), steamShortcuts=dict(state={}),
                                shell=dict(keyboardPinned=False), tileStore=self.store, screenSwap=self.swap).items():
            context.setContextProperty(name, value)
        component = self.component = QQmlComponent(self.engine)     # the window goes with it
        component.setData(b"import QtQuick\nimport QtQuick.Window\nWindow { width: 620; height: 488; visible: true; System { objectName: 'system'; anchors.fill: parent } }",
                          QUrl.fromLocalFile(QML + "/TilePagesTest.qml"))
        self.window = component.create()
        self.assertIsNotNone(self.window, component.errorString())
        self.addCleanup(self.window.deleteLater)
        self.assertTrue(QTest.qWaitForWindowActive(self.window))
        self.system = self.window.findChild(QObject, "system")
        self.row = self.window.findChild(QObject, "tilePages")
        self.width = self.row.parentItem().width()
        self.finger = QTest.createTouchDevice()

    def wait(self, done):
        for _ in range(200):
            if done():
                return
            QTest.qWait(10)
        self.fail((self.system.property("qsPage"), self.row.x()))

    def drag(self, distance):
        """Puts a finger on a tile, moves it by `distance` and leaves it there."""
        start = QPoint(480, 120)
        QTest.touchEvent(self.window, self.finger, False).press(0, start).commit()
        for step in range(1, 9):
            QTest.touchEvent(self.window, self.finger, False).move(0, start + QPoint(distance * step // 8, 0)).commit()
            QTest.qWait(15)
        return start + QPoint(distance, 0)

    def lift(self, at):
        QTest.touchEvent(self.window, self.finger, False).release(0, at).commit()

    def test_a_page_follows_the_finger_then_glides_into_place(self):
        at = self.drag(-160)
        self.assertTrue(-165 < self.row.x() < -100, self.row.x())
        self.assertEqual(self.system.property("qsPage"), 0)
        self.lift(at)
        seen = []
        self.wait(lambda: seen.append(self.row.x()) or self.row.x() == -self.width)
        self.assertEqual(self.system.property("qsPage"), 1)
        self.assertTrue(any(-self.width < x < -170 for x in seen), "it slides instead of jumping")

    def test_a_short_pull_goes_back(self):
        self.lift(self.drag(-35))
        self.wait(lambda: self.row.x() == 0)
        self.assertEqual(self.system.property("qsPage"), 0)

    def test_the_first_page_gives_only_a_little(self):
        at = self.drag(120)
        self.assertTrue(0 < self.row.x() < 40, self.row.x())
        self.lift(at)
        self.wait(lambda: self.row.x() == 0)

    def test_tiles_of_other_pages_work_there_and_are_out_of_reach_before(self):
        def items(parent):
            for child in parent.childItems():
                yield child
                yield from items(child)
        tile = next(item for item in items(self.row) if item.property("label") == "Swap screens")
        self.assertFalse(tile.isVisible())
        self.system.setProperty("qsPage", 1)
        self.wait(lambda: self.row.x() == -self.width)
        self.assertTrue(tile.isVisible())
        at = tile.mapToScene(tile.boundingRect().center()).toPoint()
        QTest.touchEvent(self.window, self.finger, False).press(0, at).commit()
        QTest.qWait(20)
        self.lift(at)
        self.wait(lambda: self.swap.taps == 1)


if __name__ == "__main__":
    unittest.main()
