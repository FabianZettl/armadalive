import os, stat, tempfile, unittest
from unittest import mock

from tests.common import app, dispose_qt, wait_for

from armadalive import gamescope, xspy

NAMES = ("GAMESCOPE_FOCUSED_APP_GFX", "GAMESCOPE_FOCUSED_APP")


def fake_xprop(directory, script):
    """An xprop that runs the given shell lines; $@ holds the arguments it was given."""
    path = os.path.join(directory, "xprop")
    with open(path, "w") as file:
        file.write("#!/bin/sh\n" + script)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class Parse(unittest.TestCase):
    def test_lines_of_xprop(self):
        self.assertEqual(xspy.parse("GAMESCOPE_FOCUSED_APP(CARDINAL) = 769\n"), ("GAMESCOPE_FOCUSED_APP", 769))
        self.assertEqual(xspy.parse("GAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = 1, 2, 3"), ("GAMESCOPE_FOCUSABLE_WINDOWS", 1))
        self.assertEqual(xspy.parse("GAMESCOPE_FOCUSED_APP_GFX:  not found."), ("GAMESCOPE_FOCUSED_APP_GFX", None))
        self.assertIsNone(xspy.parse("GAMESCOPE_FOCUSED_APP:  no such atom on any window."))
        self.assertIsNone(xspy.parse(""))


class Spy(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()

    def spy(self, script, **kw):
        spy = xspy.RootSpy(None, NAMES, dict(os.environ), program=fake_xprop(self.directory, script), **kw)
        self.addCleanup(dispose_qt, spy)
        self.addCleanup(spy.stop)
        seen, running = [], []
        spy.changed.connect(seen.append)
        spy.runningChanged.connect(running.append)
        return spy, seen, running

    def test_reports_each_change_of_a_long_running_xprop(self):
        spy, seen, running = self.spy(
            '[ "$1 $2" = "-root -spy" ] || exit 2\n'
            'echo "GAMESCOPE_FOCUSED_APP_GFX(CARDINAL) = 769"; echo "GAMESCOPE_FOCUSED_APP(CARDINAL) = 769"\n'
            'sleep 0.2; echo "GAMESCOPE_FOCUSED_APP_GFX(CARDINAL) = 1562430"\n'
            'sleep 0.2; echo "GAMESCOPE_FOCUSED_APP_GFX:  not found."\nsleep 30\n')
        wait_for(lambda: len(seen) == 3)
        self.assertEqual(running, [True])
        self.assertEqual(seen, [dict.fromkeys(NAMES, 769), {NAMES[0]: 1562430, NAMES[1]: 769}, {NAMES[1]: 769}])
        self.assertTrue(spy.running)

    def test_an_xprop_that_ends_is_started_again_and_nothing_counts_meanwhile(self):
        count = os.path.join(self.directory, "starts")
        spy, seen, running = self.spy(
            f'echo x >> "{count}"\n'
            'echo "GAMESCOPE_FOCUSED_APP_GFX(CARDINAL) = 1"; echo "GAMESCOPE_FOCUSED_APP(CARDINAL) = 2"\n'
            '[ "$(wc -l < "' + count + '")" -gt 1 ] && sleep 30\n', retry=50)
        wait_for(lambda: running == [True, False, True])
        self.assertEqual(seen, [{NAMES[0]: 1, NAMES[1]: 2}] * 2)
        self.assertTrue(spy.running)

    def test_no_xprop_means_no_spy(self):
        spy = xspy.RootSpy(None, NAMES, program=os.path.join(self.directory, "missing"))
        self.addCleanup(dispose_qt, spy)
        self.assertFalse(spy.running)


class GamescopeSpy(unittest.TestCase):
    def test_the_pollers_rest_while_the_spy_runs_and_its_changes_count(self):
        with mock.patch.object(gamescope, "_read_fps"), \
                mock.patch.object(gamescope, "_read_focus", return_value=None), \
                mock.patch.object(gamescope, "_read_display", return_value=None), \
                mock.patch.object(gamescope, "RootSpy") as spy:
            obj = gamescope.Gamescope()
            try:
                focus = []
                obj.focusChanged.connect(focus.append)
                obj._spying(True)
                self.assertFalse(obj._focus_poller._timer.isActive() or obj._display_poller._timer.isActive())
                obj._spied({"GAMESCOPE_FOCUSED_APP_GFX": 1562430, "GAMESCOPE_FOCUSED_APP": 769,
                            "GAMESCOPE_FPS_LIMIT": 60, "GAMESCOPE_DISPLAY_REFRESH_RATE_FEEDBACK": 120})
                self.assertEqual(focus, ["1562430"])
                self.assertEqual((obj.state["limit"], obj.state["refresh"], obj.state["hz"]), (60, 120, 0))
                obj._spying(False)
                self.assertTrue(obj._focus_poller._timer.isActive() and obj._display_poller._timer.isActive())
                spy.assert_called_once()
            finally:
                dispose_qt(obj)
