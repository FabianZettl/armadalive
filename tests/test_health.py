"""The health check: what it says about ES-DE's artwork."""
import tempfile, unittest
from pathlib import Path
from unittest import mock

from tests.common import runtime_object, touch
from PySide6.QtCore import QObject

from armadalive import esdelib, health, nowplaying


class Steam(QObject):
    connected = True


class Media(unittest.TestCase):
    def setUp(self):
        self.es = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(nowplaying, "ES", self.es))
        self.enterContext(mock.patch.object(nowplaying, "MEDIA", self.es + "/downloaded_media"))
        self.games = self.enterContext(mock.patch.object(esdelib, "has_games", return_value=True))

    def test_nothing_scraped(self):
        self.assertEqual(health._media(), "empty")
        Path(self.es, "downloaded_media/snes/marquees").mkdir(parents=True)     # an empty folder is no artwork
        touch(self.es + "/downloaded_media/snes/covers/.nomedia")
        self.assertEqual(health._media(), "empty")

    def test_artwork_without_logos(self):
        touch(self.es + "/downloaded_media/snes/covers/Game.png")
        self.assertEqual(health._media(), "nologos")
        touch(self.es + "/downloaded_media/gba/marquees/Folder/Game.png")
        self.assertEqual(health._media(), "ok")

    def test_without_games_there_is_nothing_to_scrape(self):
        self.games.return_value = False
        self.assertEqual(health._media(), "nogames")

    def test_a_media_folder_set_in_es_de_is_used(self):
        touch(self.es + "/settings/es_settings.xml", f'<string name="MediaDirectory" value="{self.es}/A &amp; B/" />')
        self.assertEqual(nowplaying.media_dir(), self.es + "/A & B")
        touch(self.es + "/A & B/snes/marquees/Game.png")
        self.assertEqual(health._media(), "ok")
        self.assertTrue(nowplaying._game_art("snes", "Game")["logo"].endswith("/snes/marquees/Game.png"))

    def test_an_empty_setting_means_the_default_folder(self):
        touch(self.es + "/settings/es_settings.xml", '<string name="MediaDirectory" value="" />')
        self.assertEqual(nowplaying.media_dir(), self.es + "/downloaded_media")


class Checks(unittest.TestCase):
    def media(self, state):
        with mock.patch.object(health, "_checks", return_value=(True, True, state, True)), \
                runtime_object(health.Health(Steam())) as obj:
            obj._apply((True, True, state, True))
            return next((check for check in obj.checks if check["id"] == "media"), None)

    def test_missing_artwork_is_optional_and_names_what_is_missing(self):
        self.assertEqual(self.media("empty"), dict(id="media", ok=False, optional=True, hint=health.MEDIA_HINTS["empty"]))
        self.assertEqual(self.media("nologos")["hint"], health.MEDIA_HINTS["nologos"])
        self.assertTrue(self.media("ok")["ok"])

    def test_without_games_the_check_is_left_out(self):
        self.assertIsNone(self.media("nogames"))

    def test_the_hints_have_a_german_version(self):
        text = (Path(health.__file__).parent / "qml" / "Tr.qml").read_text()
        for hint in health.MEDIA_HINTS.values():
            self.assertIn(f'"{hint}":', text)


class HasGames(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        touch(self.root + "/cache/es_systems.xml", """<systemList><system><name>snes</name><path>%ROMPATH%/snes</path>
            <extension>.sfc .SFC</extension></system></systemList>""")
        self.enterContext(mock.patch.object(esdelib, "CACHE", self.root + "/cache"))
        self.enterContext(mock.patch.object(esdelib, "ES", self.root + "/es"))
        self.enterContext(mock.patch.object(esdelib, "_rom_dir", return_value=self.root + "/roms"))
        self.enterContext(mock.patch.dict("os.environ", HOME=self.root))

    def test_only_files_es_de_can_play_count(self):
        touch(self.root + "/roms/snes/systeminfo.txt")
        self.assertFalse(esdelib.has_games())
        touch(self.root + "/roms/snes/Game.sfc")
        self.assertTrue(esdelib.has_games())

    def test_the_default_rom_folder_of_es_de_counts(self):
        touch(self.root + "/ROMs/snes/Europe/Game.sfc")
        self.assertTrue(esdelib.has_games())

    def test_unknown_systems_do_not_hide_the_check(self):
        with mock.patch.object(esdelib, "CACHE", self.root + "/none"):
            self.assertTrue(esdelib.has_games())


if __name__ == "__main__":
    unittest.main()
