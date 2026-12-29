import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QThread, QUrl
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from armadalive.palette import Palette
from tests.common import app


class PaletteRequests(unittest.TestCase):
    def test_latest_request_replaces_pending_work_and_discards_stale_result(self):
        palette = Palette()
        self.assertTrue(callable(getattr(palette, "request", None)))
        owner = QThread.currentThread()
        started = threading.Event()
        release = threading.Event()
        reads = []
        published = []
        palette.changed.connect(lambda: published.append((palette.color, QThread.currentThread())))

        def read(url):
            reads.append((url, QThread.currentThread()))
            if url == "first":
                started.set()
                release.wait(2)
            return url

        with patch("armadalive.palette._read_accent", side_effect=read):
            try:
                palette.request("first", True)
                self.assertTrue(started.wait(1))
                self.assertEqual(palette.color, "")
                palette.request("skipped", True)
                palette.request("latest", True)
                self.assertEqual([url for url, _ in reads], ["first"])
            finally:
                release.set()
            self.wait_until(lambda: palette.color == "latest")

        self.assertEqual([url for url, _ in reads], ["first", "latest"])
        self.assertTrue(all(thread != owner for _, thread in reads))
        self.assertEqual(published, [("latest", owner)])

    def test_hidden_request_waits_until_resume_and_previous_color_is_retained(self):
        palette = Palette()
        self.assertTrue(callable(getattr(palette, "request", None)))
        with tempfile.TemporaryDirectory() as directory:
            red = self.make_image(directory, "red", 0xffff0000)
            green = self.make_image(directory, "green", 0xff00ff00)
            palette.request(red, True)
            self.wait_until(lambda: palette.color == "ff0000")
            palette.request(green, False)
            QTest.qWait(40)
            self.assertEqual(palette.color, "ff0000")
            palette.request(green, True)
            self.wait_until(lambda: palette.color == "00ff00")
            palette.request("file:///missing-artwork", True)
            self.wait_until(lambda: palette.color == "")

    @staticmethod
    def make_image(directory, name, color):
        path = Path(directory) / (name + ".png")
        image = QImage(64, 32, QImage.Format.Format_RGB32)
        image.fill(color)
        assert image.save(str(path))
        return QUrl.fromLocalFile(str(path)).toString()

    def wait_until(self, predicate):
        for _ in range(100):
            if predicate():
                return
            app.processEvents()
            # qWait can retain the interpreter lock while the Python worker needs it.
            time.sleep(0.01)
        self.assertTrue(predicate())


class SteamAccentColour(unittest.TestCase):
    """The setting "Accent from Steam": Steam's --gpColor-Blue, which Decky CSS Loader themes override."""

    def test_computed_colours_are_read_and_anything_else_is_refused(self):
        from armadalive.palette import css_rgb
        self.assertEqual(css_rgb("rgb(153, 248, 255)"), "99f8ff")       # Colored Toggles' hsla(184, 100%, 80%, 1)
        self.assertEqual(css_rgb("rgba(26, 159, 255, 0.5)"), "1a9fff")  # the alpha does not matter for an accent
        self.assertEqual(css_rgb(" rgb(0 128 255 / 50%) "), "0080ff")
        for junk in ("", "#1a9fff", "hsla(184, 100%, 80%, 1)", "color(srgb 1 0 0)", "rgb(300, 0, 0)", "rgb(1, 2)", None, 7):
            self.assertEqual(css_rgb(junk), "", junk)

    def test_the_themed_page_is_preferred_over_the_shared_context(self):
        from armadalive.palette import steam_accent_target

        def pages(*titles):
            return [dict(type="page", title=t, webSocketDebuggerUrl="ws://x/" + t) for t in titles]

        # CSS Loader styles Big Picture and its menus; SharedJSContext only has Steam's own blue
        self.assertEqual(steam_accent_target(pages("SharedJSContext", "QuickAccess_uid2", "Steam Big Picture Mode")),
                         "ws://x/Steam Big Picture Mode")
        self.assertEqual(steam_accent_target(pages("SharedJSContext", "notificationtoasts_uid2", "QuickAccess_uid2")),
                         "ws://x/QuickAccess_uid2")
        self.assertEqual(steam_accent_target(pages("notificationtoasts_uid2", "SharedJSContext")), "ws://x/SharedJSContext")
        self.assertIsNone(steam_accent_target(pages("Steam", "notificationtoasts_uid2")))
        self.assertIsNone(steam_accent_target([]))

    def test_reads_while_active_retries_until_steam_answers_and_keeps_the_last_colour(self):
        from armadalive import palette
        calls = []
        with patch("armadalive.steamui.eval_js", side_effect=lambda js, done, **kw: calls.append((js, done, kw))):
            accent = palette.SteamAccent()
            published = []
            accent.changed.connect(lambda: published.append(accent.color))
            self.assertEqual(accent.color, palette.STEAM_BLUE)          # Steam's own blue until Steam has answered
            accent.setActive(False)
            self.assertEqual(calls, [])                                 # off: Steam is not asked at all

            accent.setActive(True)
            self.assertEqual(len(calls), 1)
            js, done, kw = calls[0]
            self.assertIn("--gpColor-Blue", js)
            self.assertIs(kw["target"], palette.steam_accent_target)
            accent.refresh()
            self.assertEqual(len(calls), 1)                             # one read at a time

            done(None)                                                  # no port yet: Steam's blue, try again soon
            self.assertEqual((accent.color, published), (palette.STEAM_BLUE, []))
            self.assertEqual(accent._timer.interval(), accent.RETRY_MS)
            self.assertTrue(accent._timer.isActive())

            accent.refresh()
            calls[-1][1]("rgb(153, 248, 255)")
            self.assertEqual((accent.color, published), ("99f8ff", ["99f8ff"]))
            self.assertEqual(accent._timer.interval(), accent.REFRESH_MS)

            accent.refresh()
            calls[-1][1](None)                                          # Steam restarting: the last colour stays
            self.assertEqual((accent.color, published), ("99f8ff", ["99f8ff"]))

            accent.refresh()
            calls[-1][1]("rgb(153, 248, 255)")                          # the same colour again is no change
            self.assertEqual(published, ["99f8ff"])

            accent.setActive(False)                                     # hidden or switched off: no more reads
            self.assertFalse(accent._timer.isActive())
            count = len(calls)
            accent.refresh()
            self.assertEqual(len(calls), count)
            accent.setActive(True)                                      # coming back reads again at once
            self.assertEqual(len(calls), count + 1)
            calls[-1][1]("rgb(255, 92, 157)")                           # the theme changed meanwhile
            self.assertEqual(published, ["99f8ff", "ff5c9d"])

    def test_real_discovery_without_steam_falls_back_to_steams_blue(self):
        from armadalive import palette, steamui
        with patch.object(steamui, "LIST_URL", "http://127.0.0.1:0/json"):
            accent = palette.SteamAccent()
            accent.setActive(True)
            for _ in range(100):
                if not accent._busy:
                    break
                app.processEvents()
                time.sleep(0.01)
        self.assertFalse(accent._busy)
        self.assertEqual(accent.color, palette.STEAM_BLUE)
        self.assertEqual(accent._timer.interval(), accent.RETRY_MS)
        accent.setActive(False)


class SteamuLook(unittest.TestCase):
    def test_the_look_of_steamu_is_read_and_junk_means_no_steamu(self):
        from armadalive import palette
        calls = []
        with patch("armadalive.steamui.eval_js", side_effect=lambda js, done, **kw: calls.append((js, done))):
            look = palette.SteamAccent(palette.STEAMU_MODE_JS, palette.steamu_look, 5000)
            seen = []
            look.changed.connect(lambda: seen.append(look._color))
            look.setActive(True)
            self.assertIn("pcvApparence", calls[0][0])
            calls[0][1]("noir")
            self.assertEqual(look._color, "noir")
            look.refresh()
            calls[1][1]("<script>")             # not one of SteamU's looks: the last look stays (SteamU may be restarting)
            self.assertEqual((look._color, seen), ("noir", ["noir"]))
            look.setActive(False)
