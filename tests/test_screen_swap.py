"""Trading the two screens through gamescope."""
import time, unittest
from types import SimpleNamespace
from unittest import mock

from PySide6.QtCore import QObject, Signal

from tests.common import app
from armadalive import screen_swap


class Outer(QObject):
    changed = Signal()
    app = False


class Swap(unittest.TestCase):
    """A stand-in gamescope: `state` is what the root property holds, None when this gamescope cannot swap."""
    def setUp(self):
        self.state, self.calls, self.refuse = [1, 0, 0, 0], [], 0
        for patcher in (mock.patch.object(screen_swap.subprocess, "run", self.xprop), mock.patch.object(screen_swap, "run", self.ctl),
                        mock.patch.object(screen_swap, "PATIENCE", 0.3)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.outer = Outer()

    def xprop(self, argv, **_):
        text = f"{screen_swap.STATE}:  not found." if self.state is None else f"{screen_swap.STATE}(CARDINAL) = " + ", ".join(map(str, self.state))
        return SimpleNamespace(returncode=0, stdout=text)

    def ctl(self, *argv, env):
        self.assertEqual(env["GAMESCOPE_WAYLAND_DISPLAY"], screen_swap.SOCKET)
        self.calls.append(argv)
        if self.refuse is None:
            return                      # never answers
        self.state = [1, self.state[1] if self.refuse else int(argv[-1]), self.state[2] + 1, self.refuse]

    def swap(self):
        swap = screen_swap.ScreenSwap(self.outer, poll=0)
        self.notices = []
        swap.notice.connect(self.notices.append)
        self.settle(swap)
        return swap

    def settle(self, swap):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            app.processEvents()
            if not swap._commands.pending("swap") and not swap._poller._busy:
                return
            time.sleep(0.005)
        self.fail("did not settle")

    def test_a_gamescope_without_it_offers_nothing(self):
        self.state = None
        swap = self.swap()
        swap.toggle()
        self.settle(swap)
        self.assertEqual((swap.available, swap.swapped, self.calls), (False, False, []))

    def test_there_and_back(self):
        swap = self.swap()
        self.assertEqual((swap.available, swap.swapped), (True, False))
        swap.toggle()
        self.assertTrue(swap.swapped, "shown at once")
        swap.toggle()                   # a second tap meanwhile does not count
        self.settle(swap)
        self.assertTrue(swap.swapped)
        swap.toggle()
        self.settle(swap)
        self.assertFalse(swap.swapped)
        self.assertEqual([call[-1] for call in self.calls], ["1", "0"])
        self.assertEqual(self.notices, [])

    def test_a_refusal_is_explained_and_nothing_changes(self):
        for result, notice in ((3, "dual"), (4, "external"), (7, "failed"), (None, "failed")):
            self.state, self.refuse = [1, 0, 0, 0], result
            swap = self.swap()
            swap.toggle()
            self.settle(swap)
            self.assertEqual((swap.swapped, self.notices), (False, [notice]))

    def test_not_for_a_dual_screen_app(self):
        self.outer.app = True
        swap = self.swap()
        swap.toggle()
        self.settle(swap)
        self.assertEqual((swap.swapped, self.calls, self.notices), (False, [], ["dual"]))

    def test_a_dual_screen_app_that_starts_gets_the_normal_layout(self):
        self.state = [1, 1, 5, 0]
        swap = self.swap()
        self.assertTrue(swap.swapped)
        self.outer.app = True
        self.outer.changed.emit()
        self.settle(swap)
        self.assertEqual((swap.swapped, self.calls[-1][-1], self.notices), (False, "0", ["restored"]))

    def test_gamescope_undoing_it_by_itself_is_reported_once(self):
        self.state = [1, 1, 5, 0]
        swap = self.swap()
        self.state = [1, 0, 6, 8]
        for _ in range(2):
            swap._poller.refresh()
            self.settle(swap)
        self.assertEqual((swap.swapped, self.notices), (False, ["reverted"]))


if __name__ == "__main__":
    unittest.main()
