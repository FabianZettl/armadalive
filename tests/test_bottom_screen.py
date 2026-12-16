"""An AYN press with the bottom panel dark: wake it, and restart the bottom screen if it stays dark."""
import os, tempfile, unittest
from unittest import mock

from tests.common import app  # noqa: F401  (the shared Qt application)
from armadalive import bottom_screen


class Panel:
    connector = "DSI-1"

    def __init__(self, on):
        self.on = on

    def refresh(self):
        pass


class BottomScreen(unittest.TestCase):
    def setUp(self):
        self.runtime = tempfile.mkdtemp()
        open(os.path.join(self.runtime, bottom_screen.SOCKET), "w").close()
        self.sleeping = os.path.join(self.runtime, "fake-suspend.active")
        self.calls = []
        patcher = mock.patch.object(bottom_screen.subprocess, "run", lambda argv, **kw: self.calls.append((argv, kw["env"])))
        patcher.start()
        self.addCleanup(patcher.stop)

    def screen(self, on):
        self.panel = Panel(on)
        return bottom_screen.BottomScreen(self.panel, runtime=self.runtime, sleeping=self.sleeping)

    def settle(self):
        for thread in __import__("threading").enumerate():
            if thread.daemon and thread.name.startswith("Thread"):
                thread.join(2)

    def test_lit_panel_leaves_the_press_alone(self):
        self.assertFalse(self.screen(True).recover())
        self.assertEqual(self.calls, [])

    def test_dark_panel_is_woken_through_the_bottom_gamescope(self):
        screen = self.screen(False)
        self.assertTrue(screen.recover())
        self.settle()
        (argv, env), = self.calls
        self.assertEqual(argv, ["gamescopectl", "drm_sleep_internal_screen", "0"])
        self.assertEqual(env["GAMESCOPE_WAYLAND_DISPLAY"], "gamescope-secondary")
        self.assertTrue(screen.recover(), "a second press while waking is used up too")
        self.settle()
        self.assertEqual(len(self.calls), 1, "and does not wake twice")

    def test_still_dark_after_the_wake_means_a_restart(self):
        screen = self.screen(False)
        screen.recover()
        self.settle()
        screen._check.stop()
        screen._after_wake()
        argv, _ = self.calls[-1]
        self.assertEqual(argv[:5], ["systemd-run", "--user", "--collect", "--quiet", f"--unit={bottom_screen.UNIT}"])
        self.assertIn("armada-bottom-gamescope.service", argv[-3])
        self.assertEqual(argv[-1], "DSI-1")

    def test_lit_after_the_wake_means_no_restart(self):
        screen = self.screen(False)
        screen.recover()
        self.settle()
        self.panel.on = True
        screen._check.stop()
        screen._after_wake()
        self.assertEqual(len(self.calls), 1)

    def test_only_in_game_mode_and_not_while_asleep(self):
        open(self.sleeping, "w").close()
        self.assertFalse(self.screen(False).recover(), "Armada's sleep darkens every screen on purpose")
        os.unlink(self.sleeping)
        os.unlink(os.path.join(self.runtime, bottom_screen.SOCKET))
        self.assertFalse(self.screen(False).recover(), "no bottom gamescope: not Armada's Game mode")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
