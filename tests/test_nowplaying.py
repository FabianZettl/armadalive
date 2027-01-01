import builtins, os, tempfile, threading, time, unittest
from contextlib import ExitStack
from unittest import mock

from PySide6.QtCore import QTimer

from tests.common import GAME, ROMS, Fake, dispose_qt, touch, wait_for
from armadalive import gamerules, history, nowplaying as n


class Describe(unittest.TestCase):

    def test_history_and_rule_keys_consider_unlisted_and_hidden_siblings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = f"{directory}/collection"
            touch(f"{directory}/settings/es_settings.xml", f'<string name="ROMDirectory" value="{root}" />')
            touch(f"{directory}/custom_systems/es_systems.xml", """<systemList>
                <system><name>snes</name><path>%ROMPATH%/custom</path><extension>.sfc .zip</extension></system>
                </systemList>""")
            touch(f"{directory}/gamelists/snes/gamelist.xml", """<gameList>
                <game><path>./a/Same.sfc</path><hidden>true</hidden></game>
                <game><path>./a/Unique.sfc</path><name>Unique</name></game>
                </gameList>""")
            for rom in ("a/Same.sfc", "b/Same.zip", "a/Unique.sfc"):
                touch(f"{root}/custom/{rom}")
            with (mock.patch.object(n, "ES", directory), mock.patch.object(n, "GAMELISTS", directory + "/gamelists")):
                one = n.describe(dict(GAME, path=f"{root}/custom/a/Same.sfc"))
                two = n.describe(dict(GAME, path="b/Same.zip"))
                unique = n.describe(dict(GAME, path="a/Unique.sfc"))
                aliases = n.resolve_legacy_keys({"snes/Same", "snes/Unique"}, n.GAMELISTS)
            self.assertEqual((one["key"], two["key"], unique["key"]),
                             ("esde:snes/a/Same.sfc", "esde:snes/b/Same.zip", "esde:snes/a/Unique.sfc"))
            self.assertEqual(set(aliases), {"snes/Unique"})
            self.assertEqual(aliases["snes/Unique"][0], unique["key"])


    def test_unresolved_gamelist_path_cannot_make_a_legacy_rule_unique(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = f"{directory}/current/roms/snes"
            other = f"{directory}/different/roms/snes/A.sfc"
            touch(f"{folder}/A.sfc")
            touch(other)
            touch(f"{directory}/custom_systems/es_systems.xml", f"""<systemList>
                <system><name>snes</name><path>{folder}</path><extension>.sfc</extension></system>
                </systemList>""")
            touch(f"{directory}/gamelists/snes/gamelist.xml", f"<gameList><game><path>{other}</path></game></gameList>")
            with (mock.patch.object(n, "ES", directory), mock.patch.object(n, "GAMELISTS", f"{directory}/gamelists")):
                self.assertEqual(n.describe(dict(GAME, path=f"{folder}/A.sfc"))["legacyKey"], "")
                self.assertEqual(n.describe(dict(GAME, path=other))["key"], "")


    def test_retargeted_system_root_invalidates_cached_path_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            original, current = f"{directory}/original", f"{directory}/current"
            linked = f"{directory}/linked"
            for folder in (original, current):
                touch(f"{folder}/Unique.sfc")
            os.symlink(original, linked)
            touch(f"{directory}/custom_systems/es_systems.xml", f"""<systemList>
                <system><name>snes</name><path>{linked}</path><extension>.sfc</extension></system>
                </systemList>""")
            gamelists = f"{directory}/gamelists"
            touch(f"{gamelists}/snes/gamelist.xml", f"<gameList><game><path>{original}/Unique.sfc</path></game></gameList>")
            with mock.patch.object(n, "ES", directory):
                self.assertIn("snes/Unique", n.resolve_legacy_keys({"snes/Unique"}, gamelists))
                os.unlink(linked)
                os.symlink(current, linked)
                self.assertNotIn("snes/Unique", n.resolve_legacy_keys({"snes/Unique"}, gamelists))


    def test_configured_rom_root_takes_precedence_over_system_named_ancestors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = f"{directory}/snes/collection"
            touch(f"{directory}/settings/es_settings.xml", f'<string name="ROMDirectory" value="{root}" />')
            touch(f"{directory}/gamelists/snes/gamelist.xml", """<gameList>
                <game><path>./Region/Unique.sfc</path><name>Correct title</name></game>
                </gameList>""")
            touch(f"{directory}/media/snes/fanart/Region/Unique.jpg")
            with (mock.patch.object(n, "ES", directory),
                  mock.patch.object(n, "GAMELISTS", directory + "/gamelists"),
                  mock.patch.object(n, "MEDIA", directory + "/media")):
                game = n.describe(dict(GAME, path=f"{root}/snes/Region/Unique.sfc"))
            self.assertEqual(game["title"], "Correct title")
            self.assertTrue(game["fanart"].endswith("/Region/Unique.jpg"))


    def test_symlink_system_root_gives_physical_and_configured_paths_one_playing_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            physical, linked = f"{directory}/physical", f"{directory}/linked"
            relative = "nested/Unique.sfc"
            touch(f"{physical}/{relative}")
            touch(f"{physical}-other/{relative}")
            os.symlink(physical, linked)
            touch(f"{directory}/custom_systems/es_systems.xml", f"""<systemList>
                <system><name>snes</name><path>{linked}</path><extension>.sfc</extension></system>
                </systemList>""")
            with mock.patch.object(n, "ES", directory):
                for form in (relative, f"{linked}/{relative}", f"{physical}/{relative}"):
                    with self.subTest(form=form):
                        state = n.describe(dict(GAME, event="game-start", path=form))
                        self.assertEqual((state["key"], state["romPath"], state["playing"]),
                                         (f"esde:snes/{relative}", f"{linked}/{relative}", True))
                unrelated = n.describe(dict(GAME, event="game-start", path=f"{physical}-other/{relative}"))
                self.assertEqual(unrelated["key"], "")


    def test_nested_rom_title_and_media_follow_the_relative_path(self):
        with tempfile.TemporaryDirectory() as directory:
            touch(f"{directory}/snes/gamelist.xml", """<gameList>
                <game><path>./a/Same.sfc</path><name>First</name></game>
                <game><path>./b/Same.sfc</path><name>Second</name></game>
                </gameList>""")
            touch(f"{directory}/snes/fanart/a/Same.jpg")
            with mock.patch.object(n, "GAMELISTS", directory), mock.patch.object(n, "MEDIA", directory):
                game = n.describe(dict(GAME, path=f"{ROMS}/snes/a/Same.sfc"))
            self.assertEqual(game["title"], "First")
            self.assertTrue(game["fanart"].endswith("/a/Same.jpg"))

    def test_game_has_art_and_key(self):
        d = n.describe(GAME)
        self.assertEqual((d["kind"], d["title"], d["key"], d["system"]), ("game", "Super Game", "esde:snes/Super Game (EU).zip", "snes"))
        self.assertTrue(d["logo"].endswith("Super%20Game%20%28EU%29.png") or d["logo"].endswith("Super Game (EU).png"))
        self.assertTrue(d["fanart"] and d["manual"])
        self.assertFalse(d["playing"])
        self.assertTrue(n.describe(dict(GAME, event="game-start"))["playing"])

    def test_idle_and_system(self):
        self.assertEqual(n.describe({})["kind"], "idle")
        self.assertEqual(n.describe({"event": "quit"})["kind"], "idle")
        s = n.describe({"event": "system-select", "system": "snes", "systemName": "Super Nintendo", "t": 1})
        self.assertEqual((s["kind"], s["title"], s["system"]), ("system", "Super Nintendo", "snes"))

    def test_system_name_cannot_escape_the_media_folder(self):
        for system in (".", "..", "../../etc", "/tmp", "snes/other", "snes\0extra"):
            with self.subTest(system=system):
                self.assertEqual(n.describe(dict(event="system-select", system=system, t=1))["kind"], "idle")


class Precedence(unittest.TestCase):
    """What is in front decides: Steam UI, a Steam game, then ES-DE's world."""

    def setUp(self):
        # Precedence tests supply their own process snapshots and ES-DE events.
        with (mock.patch.object(n.NowPlaying, "_scan"),
              mock.patch.object(n.NowPlaying, "_poll")):
            self.np = n.NowPlaying(Fake(), Fake())
        self.addCleanup(dispose_qt, self.np)
        self.psx = dict(event="game-start", system="psx", name="Digimon", path=f"{ROMS}/psx/Digimon.chd")

    def title(self):
        self.np._update()
        wait_for(lambda: not self.np.state.get("metadataPending"))
        return self.np._state["title"]

    def test_browsing_beats_a_lingering_emulator(self):
        self.np._esde, self.np._event, self.np._proc, self.np._shortcut = True, GAME, self.psx, True
        self.assertEqual(self.title(), "Super Game")

    def test_a_started_game_shows_the_running_emulator(self):
        self.np._esde, self.np._event, self.np._proc = True, dict(GAME, event="game-start"), self.psx
        self.assertEqual(self.title(), "Digimon")

    def test_steam_ui_selection_beats_everything_behind_it(self):
        self.np._ui_app, self.np._ui_focus, self.np._esde, self.np._event, self.np._proc = (1190170, "OlliOlli"), True, True, GAME, self.psx
        self.assertEqual(self.title(), "OlliOlli")

    def test_a_launching_steam_game_is_held_but_a_shortcut_in_front_ends_the_hold(self):
        self.np._ui_app, self.np._hold = (1190170, "OlliOlli"), time.monotonic() + 25
        self.assertEqual(self.title(), "OlliOlli")
        self.np._esde, self.np._event, self.np._shortcut = True, GAME, True
        self.assertEqual(self.title(), "Super Game")

    def test_a_stale_event_is_ignored_when_es_de_is_closed(self):
        self.np._event, self.np._esde = GAME, False
        self.assertEqual(self.np._state["kind"] if self.np._update() is None else "", "idle")

    def test_snapshot_pin_holds_still(self):
        self.np.pin(GAME)
        self.assertTrue(all(self.np.state[field] for field in ("logo", "fanart", "manual")))
        self.np._ui_focus, self.np._esde = True, False
        self.np._update()
        self.assertEqual(self.np._state["title"], "Super Game")

    def close_history(self, tracker):
        try:
            tracker.pauseWrites()
            tracker.flush()
        finally:
            tracker._np.history = None
            dispose_qt(tracker)

    def test_busy_metadata_does_not_block_or_drop_an_intervening_game_start(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as resources:
            touch(f"{directory}/snes/gamelist.xml", """<gameList>
                <game><path>./A.sfc</path><name>Scraped A</name></game>
                <game><path>./B.sfc</path><name>Scraped B</name></game>
                </gameList>""")
            entered, release, returned = threading.Event(), threading.Event(), threading.Event()
            threads, published, ticks = [], [], []
            metadata = n._read_metadata

            def delayed(request):
                if request is not None and request[:3] == ("game", "snes", "A.sfc"):
                    threads.append(threading.get_ident())
                    entered.set()
                    release.wait(2)
                    returned.set()
                return metadata(request)

            with (mock.patch.object(n, "GAMELISTS", directory),
                  mock.patch.object(n, "STATE", directory + "/no-state.json"),
                  mock.patch.object(n, "running_game", return_value=None),
                  mock.patch.object(n, "esde_running", return_value=True),
                  mock.patch.object(n, "steam_running", return_value=False),
                  mock.patch.object(n, "_read_metadata", side_effect=delayed)):
                backend = n.NowPlaying(Fake(), Fake())
                path = f"{directory}/history.json"
                touch(path, '{"imported": true}')
                tracker = history.History(backend, path)
                resources.callback(dispose_qt, backend)
                resources.callback(self.close_history, tracker)
                backend.history = tracker
                rules_path = f"{directory}/rules.json"
                touch(rules_path, '{"rules": {"game:esde:snes/A.sfc": {"fps": 30}}}')
                display = mock.Mock()
                with mock.patch.object(gamerules, "CONFIG", rules_path):
                    rules = gamerules.GameRules(backend, display, mock.Mock())
                resources.callback(dispose_qt, rules)
                backend.changed.connect(lambda: published.append(dict(backend.state)))
                backend._esde = True
                backend._event = dict(GAME, path="A.sfc", name="Event A")
                try:
                    backend._update()
                    QTimer.singleShot(0, lambda: ticks.append(True))
                    wait_for(lambda: entered.is_set() and ticks)
                    self.assertNotEqual(threads, [threading.get_ident()])
                    self.assertFalse(returned.is_set())
                    self.assertEqual(backend.state["title"], "Event A")
                    backend._event = dict(backend._event, event="game-start")
                    backend._update()
                    self.assertTrue(backend.state["playing"])
                    self.assertEqual(backend.state["key"], "esde:snes/A.sfc")
                    display.setFpsLimit.assert_called_once_with(30)
                    tracker._open[3] -= 12
                    backend._event = dict(GAME, path="B.sfc", name="Event B")
                    backend._update()
                    self.assertFalse(backend.state["playing"])
                finally:
                    release.set()
                wait_for(lambda: backend.state["title"] == "Scraped B")
                self.assertNotIn("Scraped A", [state["title"] for state in published])
                self.assertIn(("esde:snes/A.sfc", True), [(state["key"], state["playing"]) for state in published])
                self.assertGreaterEqual(tracker.info("esde:snes/A.sfc")["total"], 12)
                self.assertEqual(tracker.info("esde:snes/A.sfc")["plays"], 1)

    def test_matching_metadata_enriches_the_open_history_session(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as resources:
            path = f"{directory}/history.json"
            touch(path, '{"imported": true}')
            tracker = history.History(self.np, path)
            resources.callback(self.close_history, tracker)
            self.np.history = tracker
            self.np._event, self.np._esde = dict(GAME, event="game-start"), True
            self.np._update()
            key = "esde:snes/Super Game (EU).zip"
            self.assertEqual(tracker.games[key]["plays"], 1)
            self.assertEqual(tracker.games[key]["title"], "x")
            wait_for(lambda: bool(tracker.games[key].get("art")))
            self.assertEqual((tracker.games[key]["title"], tracker.games[key]["plays"]), ("Super Game", 1))

    def test_blocked_steam_manifest_does_not_block_focus_changes_or_publish_late(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = f"{directory}/steamapps/appmanifest_42.acf"
            touch(manifest, '"name" "Old Steam game"')
            touch(f"{directory}/steamapps/appmanifest_43.acf", '"name" "Superseded Steam game"')
            entered, release = threading.Event(), threading.Event()
            reads, published = [], []
            read = builtins.open

            def blocked(path, *args, **kwargs):
                if path == manifest:
                    reads.append(threading.get_ident())
                    entered.set()
                    release.wait(1)
                return read(path, *args, **kwargs)

            self.np.changed.connect(lambda: published.append(self.np.state["key"]))
            with (mock.patch.object(n, "STEAM_LIBRARIES", [directory]),
                  mock.patch("builtins.open", side_effect=blocked)):
                try:
                    self.np._focus("42")
                    wait_for(entered.is_set)
                    self.np._focus("43")
                    self.np._ui_selected(10, "Current selection")
                    self.np._focus("769")
                    self.assertNotEqual(reads, [threading.get_ident()])
                    self.assertEqual((self.np.state["key"], self.np.state["playing"]), ("steam/10", False))
                finally:
                    release.set()
                wait_for(lambda: not self.np._focus_lookup._busy)
                self.assertNotIn("steam/42", published)
                self.assertNotIn("steam/43", published)

    def test_process_scan_preserves_foreground_during_steam_focus_lookup(self):
        background = dict(GAME, event="game-start")
        background_key = "esde:snes/Super Game (EU).zip"
        for outcome, expected in (
            ("known", "steam/42"),
            ("missing", background_key),
            ("failed", background_key),
            ("unfocused", background_key),
        ):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory:
                manifest = f"{directory}/steamapps/appmanifest_42.acf"
                touch(f"{directory}/steamapps/appmanifest_41.acf", '"name" "Previous Steam game"')
                if outcome != "missing":
                    touch(manifest, '"name" "Next Steam game"')
                entered, release = threading.Event(), threading.Event()
                read = builtins.open

                def blocked(path, *args, **kwargs):
                    if path == manifest:
                        entered.set()
                        release.wait()
                        if outcome == "failed":
                            raise RuntimeError("Steam manifest reader failed")
                    return read(path, *args, **kwargs)

                self.np._focus("")
                self.np._scan((None, False, False))
                with (mock.patch.object(n, "STEAM_LIBRARIES", [directory]),
                      mock.patch("builtins.open", side_effect=blocked)):
                    self.np._focus("41")
                    wait_for(lambda: self.np.state["key"] == "steam/41")
                    try:
                        self.np._focus("42")
                        wait_for(entered.is_set)
                        self.np._scan((background, True, True))
                        self.assertTrue(self.np.running)
                        self.assertEqual((self.np.state["key"], self.np.state["playing"]), ("steam/41", True))
                        if outcome == "unfocused":
                            self.np._focus("")
                            self.assertEqual(self.np.state["key"], background_key)
                    finally:
                        release.set()
                        # Settle even a canceled lookup before checking the fallback.
                        wait_for(lambda: not self.np._focus_lookup._busy)
                    wait_for(lambda: (self.np.state["key"], self.np.state["playing"]) == (expected, True))

    def test_known_steam_start_precedes_its_blocked_artwork(self):
        with tempfile.TemporaryDirectory() as directory:
            touch(f"{directory}/steamapps/appmanifest_42.acf", '"name" "Steam game"')
            entered, release = threading.Event(), threading.Event()
            first = n._first

            def blocked(pattern):
                if "/42/" in pattern:
                    entered.set()
                    release.wait(1)
                return first(pattern)

            with (mock.patch.object(n, "STEAM_LIBRARIES", [directory]),
                  mock.patch.object(n, "_first", side_effect=blocked)):
                try:
                    self.np._focus("42")
                    wait_for(entered.is_set)
                    self.assertEqual((self.np.state["key"], self.np.state["title"], self.np.state["playing"]),
                                     ("steam/42", "Steam game", True))
                    self.assertTrue(self.np.state.get("metadataPending"))
                finally:
                    release.set()
                wait_for(lambda: not self.np.state.get("metadataPending"))


class RunningGame(unittest.TestCase):

    def test_one_walk_of_proc_answers_every_question(self):
        procs = [("7", [b"/usr/bin/es-de", b""]),
                 ("9", [b"reaper", b"SteamLaunch", b"AppId=1562430", b"--", b"/games/DREDGE.exe", b""])]
        with mock.patch.object(n, "processes", return_value=procs) as walk:
            self.assertEqual(n._running(), (None, True, True))
        walk.assert_called_once_with()
        self.assertFalse(n.steam_running([("9", [b"reaper", b"SteamLaunch", b"AppId=1", b"--", b"/apps/ES-DE.AppImage", b""])]))
        self.assertFalse(n.esde_running(procs[1:]))


    def test_a_nested_rom_keeps_every_path_component(self):
        rom = f"{ROMS}/gbc/Region/Nested/My Game.gbc"
        a, b, c = self.cmdline(rom)
        with a, b, c:
            game = n.running_game()
        self.assertEqual(game["path"], f"{ROMS}/gbc/Region/Nested/My Game.gbc")
        self.assertEqual(game["name"], "My Game")


    def test_detects_running_rom_under_a_custom_system_root(self):
        with tempfile.TemporaryDirectory() as directory:
            rom = f"{directory}/outside-roms/Region/Unique.sfc"
            touch(f"{directory}/custom_systems/es_systems.xml", f"""<systemList>
                <system><name>snes</name><path>{directory}/outside-roms</path><extension>.sfc</extension></system>
                </systemList>""")
            read_file = builtins.open
            read_proc = mock.mock_open(read_data=f"retroarch\0-L\0/cores/core.so\0{rom}\0".encode())
            with (mock.patch.object(n, "ES", directory),
                  mock.patch("os.listdir", return_value=["42"]),
                  mock.patch("builtins.open", side_effect=lambda path, *a, **kw:
                             read_proc(path, *a, **kw) if str(path).startswith("/proc/") else read_file(path, *a, **kw))):
                game = n.running_game()
                self.assertEqual((game["system"], game["path"], n.describe(game)["key"]),
                                 ("snes", rom, "esde:snes/Region/Unique.sfc"))


    def test_detects_physical_path_for_a_symlink_configured_system(self):
        with tempfile.TemporaryDirectory() as directory:
            physical, linked = f"{directory}/physical", f"{directory}/linked"
            rom = f"{physical}/Region/Unique.sfc"
            touch(rom)
            os.symlink(physical, linked)
            touch(f"{directory}/custom_systems/es_systems.xml", f"""<systemList>
                <system><name>snes</name><path>{linked}</path><extension>.sfc</extension></system>
                </systemList>""")
            read_file = builtins.open
            read_proc = mock.mock_open(read_data=f"retroarch\0{rom}\0".encode())
            with (mock.patch.object(n, "ES", directory), mock.patch("os.listdir", return_value=["42"]),
                  mock.patch("builtins.open", side_effect=lambda path, *a, **kw:
                             read_proc(path, *a, **kw) if str(path).startswith("/proc/") else read_file(path, *a, **kw))):
                game = n.running_game()
                self.assertIsNotNone(game)
                self.assertEqual((game["path"], n.describe(game)["key"]),
                                 (f"{linked}/Region/Unique.sfc", "esde:snes/Region/Unique.sfc"))

    def cmdline(self, rom):
        args = b"\0".join(a.encode() for a in ("retroarch", "-L", "/cores/x.so", rom, "--appendconfig", "/c.cfg")) + b"\0"
        return mock.patch("builtins.open", mock.mock_open(read_data=args)), mock.patch("os.listdir", return_value=["42"]), mock.patch.object(n, "_rom_dir", return_value=ROMS)

    def test_a_rom_under_another_mount_of_the_same_card_is_found(self):   # what Ludo starts: /run/media/EXT instead of /run/media/armada/EXT
        for rom in ("/run/media/EXT/Emulation/roms/gbc/Pokemon - Silver.gbc", ROMS + "/gbc/Pokemon - Silver.gbc"):
            a, b, c = self.cmdline(rom)
            with a, b, c, mock.patch.object(n, "_same_file", return_value=True):
                game = n.running_game()
            self.assertEqual((game["system"], game["name"]), ("gbc", "Pokemon - Silver"))


class RomDirectory(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.card = self.home + "/card/roms"
        self.enterContext(mock.patch.dict(os.environ, HOME=self.home))
        self.enterContext(mock.patch.object(n, "ES", self.home + "/ES-DE"))
        self.enterContext(mock.patch.object(n, "CARD_ROMS", self.card))

    def setting(self, value):
        touch(self.home + "/ES-DE/settings/es_settings.xml", f'<string name="ROMDirectory" value="{value}" />')

    def test_without_a_setting_it_is_the_default_of_es_de(self):
        self.assertEqual(n._rom_dir(), self.home + "/ROMs")     # no settings file yet
        self.setting("")
        self.assertEqual(n._rom_dir(), self.home + "/ROMs")

    def test_the_card_is_used_only_where_there_is_no_default_folder(self):
        self.setting("")
        os.makedirs(self.card)
        self.assertEqual(n._rom_dir(), self.card)
        os.mkdir(self.home + "/ROMs")
        self.assertEqual(n._rom_dir(), self.home + "/ROMs")

    def test_the_setting_wins(self):
        os.mkdir(self.home + "/ROMs")
        os.makedirs(self.card)
        self.setting("~/Games/")
        self.assertEqual(n._rom_dir(), self.home + "/Games")


if __name__ == "__main__":
    unittest.main()
