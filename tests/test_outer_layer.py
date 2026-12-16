"""ArmadaLive over an app that covers the whole bottom Plasma session (an Android game's second screen)."""
import os, tempfile, time, unittest
from types import SimpleNamespace
from unittest import mock

from tests.common import app
from armadalive import outer_layer

PLASMA, KWIN, GAME = 4194304, 3264, 2147483657
ALONE = "GAMESCOPE_FOCUSED_WINDOW(CARDINAL) = 4194304\nGAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = 4194304, 4194304, 3264\nARMADALIVE_LIFTED:  not found."
COVERED = "GAMESCOPE_FOCUSED_WINDOW(CARDINAL) = 2147483657\nGAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = 2147483657, 2630865240, 48843, 4194304, 4194304, 3264\nARMADALIVE_LIFTED:  not found."
OVER = "GAMESCOPE_FOCUSED_WINDOW(CARDINAL) = 2147483657\nGAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = 2147483657, 2630865240, 48843\nARMADALIVE_LIFTED(CARDINAL) = 4194304"
CLOSED = "GAMESCOPE_FOCUSED_WINDOW(CARDINAL) = 0\nGAMESCOPE_FOCUSABLE_WINDOWS(CARDINAL) = \nARMADALIVE_LIFTED(CARDINAL) = 4194304"


class Parse(unittest.TestCase):
    def test_what_gamescope_reports(self):
        for text, expected in ((ALONE, (PLASMA, False, False, False)), (COVERED, (PLASMA, True, True, False)),
                               (OVER, (PLASMA, True, True, True)), (CLOSED, (PLASMA, False, False, True)), ("", (0, False, False, False))):
            self.assertEqual(outer_layer.parse(text, lambda pid: pid == KWIN), expected, text)

    def test_an_app_behind_plasma_does_not_cover_it(self):
        text = COVERED.replace("WINDOW(CARDINAL) = 2147483657", "WINDOW(CARDINAL) = 4194304")
        self.assertEqual(outer_layer.parse(text, lambda pid: pid == KWIN), (PLASMA, True, False, False))


class Layer(unittest.TestCase):
    def setUp(self):
        self.runtime = tempfile.mkdtemp()
        self.text, self.calls = ALONE, []
        for patcher in (mock.patch.object(outer_layer.subprocess, "run", self.read), mock.patch.object(outer_layer, "run", self.write),
                        mock.patch.object(outer_layer, "is_kwin", lambda pid: pid == KWIN),
                        mock.patch.object(outer_layer.parse, "__defaults__", (lambda pid: pid == KWIN,))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def read(self, argv, env, **_):
        self.assertEqual(env["DISPLAY"], ":2")
        return SimpleNamespace(returncode=0, stdout=self.text)

    def write(self, *argv, env):
        self.assertEqual(env["DISPLAY"], ":2")
        self.calls.append(argv)
        if argv[:2] == ("xprop", "-root"):
            self.text = OVER if "-set" in argv else (COVERED if self.text == OVER else ALONE)

    def armada(self):
        open(os.path.join(self.runtime, outer_layer.SOCKET), "w").close()
        with open(os.path.join(self.runtime, outer_layer.ENV_FILE), "w") as file:
            file.write("ENABLE_GAMESCOPE_WSI=1\nDISPLAY=:2\nWAYLAND_DISPLAY=gamescope-secondary\n")

    def layer(self):
        layer = outer_layer.OuterLayer(runtime=self.runtime, poll=0)
        self.wait(lambda: not layer._poller._busy)
        return layer

    def wait(self, done):
        deadline = time.monotonic() + 3
        while not done() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        self.assertTrue(done())

    def settle(self, layer):
        self.wait(lambda: not layer._commands.pending("role") and not layer._poller._busy)

    def test_without_a_bottom_gamescope_nothing_is_covered_and_nothing_is_done(self):
        self.text = COVERED
        layer = self.layer()
        layer.lift()
        layer.drop()
        self.settle(layer)
        self.assertEqual((layer.covered, layer.lifted, self.calls), (False, False, []))

    def test_plasma_alone_is_left_as_it_is(self):
        self.armada()
        layer = self.layer()
        layer.lift()
        self.settle(layer)
        self.assertEqual((layer.covered, layer.lifted, self.calls), (False, False, []))

    def test_over_the_app_and_back(self):
        self.armada()
        self.text = COVERED
        layer = self.layer()
        self.assertEqual((layer.covered, layer.lifted), (True, False))
        layer.lift()
        self.assertEqual((layer.covered, layer.lifted), (False, True), "known at once, for the next press")
        self.settle(layer)
        self.assertEqual((layer.covered, layer.lifted), (False, True))
        self.assertEqual([call[-2:] for call in self.calls], [("ARMADALIVE_LIFTED", "4194304"), ("STEAM_INPUT_FOCUS", "1"), ("STEAM_OVERLAY", "1")])
        self.calls.clear()
        layer.drop()
        self.assertEqual((layer.covered, layer.lifted), (True, False))
        self.settle(layer)
        self.assertEqual((layer.covered, layer.lifted), (True, False))
        self.assertEqual([call[-2:] for call in self.calls], [("-remove", "STEAM_OVERLAY"), ("-remove", "STEAM_INPUT_FOCUS"), ("-remove", "ARMADALIVE_LIFTED")])

    def test_when_the_app_is_closed_plasma_is_an_ordinary_window_again(self):
        self.armada()
        self.text = OVER                # also: found like this after a restart of ArmadaLive
        layer = self.layer()
        self.assertTrue(layer.lifted)
        self.text = CLOSED
        layer._poller.refresh()
        self.wait(lambda: len(self.calls) == 3)
        self.settle(layer)
        self.assertEqual((layer.covered, layer.lifted), (False, False))


if __name__ == "__main__":
    unittest.main()
