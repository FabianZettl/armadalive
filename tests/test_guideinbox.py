import os, tempfile, unittest
from unittest import mock

from tests.common import delete_qobject, touch, wait_for
from armadalive import guideinbox, guides


class Now:
    def __init__(self, **state):
        self.state = state


class History:
    def __init__(self, *games):
        self.games = games

    def recent(self, limit=12):
        return [(key, dict(title=title, last=1)) for key, title in self.games][:limit]


class Inbox(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = self.dir.name + "/Guides"
        home = mock.patch.dict(os.environ, {"HOME": self.dir.name, "ARMADALIVE_GUIDES_DIR": self.root})
        home.start()
        self.addCleanup(home.stop)
        settle = mock.patch.object(guideinbox, "SETTLE_MS", 50)
        settle.start()
        self.addCleanup(settle.stop)

    def inbox(self, now=None, history=None):
        box = guideinbox.GuideInbox(now or Now(kind="game", key="steam/1562430", title="DREDGE"), history or History(), self.root)
        self.addCleanup(delete_qobject, box)
        arrived = []
        box.arrived.connect(arrived.append)
        return box, arrived

    def test_a_file_goes_to_the_game_in_front_and_a_link_into_its_links(self):
        box, arrived = self.inbox()
        touch(self.root + "/Inbox/Map.pdf", "%PDF-1.4")
        touch(self.root + "/Inbox/shared.url", "[InternetShortcut]\nURL=https://steamcommunity.com/sharedfiles/filedetails/?id=2956335676\n")
        touch(self.root + "/Inbox/Big FAQ.txt", "plain text guide\n" * 10)
        touch(self.root + "/Inbox/photo.heic", "x")
        touch(self.root + "/Inbox/Half.pdf.part", "x")
        wait_for(lambda: len(arrived) == 4)
        folder = self.root + "/DREDGE"
        self.assertTrue(os.path.exists(folder + "/Map.pdf"))
        self.assertTrue(os.path.exists(folder + "/Big FAQ.txt"))
        self.assertTrue(os.path.exists(self.dir.name + "/Downloads/photo.heic"))      # not a guide: passed on, untouched
        self.assertTrue(os.path.exists(self.root + "/Inbox/Half.pdf.part"))           # still arriving
        self.assertEqual(sorted(a["kind"] for a in arrived), ["guide", "guide", "link", "other"])
        found = {e["title"]: e for e in guides.local_guides("DREDGE", "1562430", self.root)}
        self.assertEqual(found["2956335676"]["id"], "steam:2956335676")             # a Steam guide link reads as a Steam guide
        self.assertEqual(found["Map"]["kind"], "pdf")

    def test_a_text_file_holding_only_an_address_is_a_link(self):
        box, arrived = self.inbox()
        touch(self.root + "/Inbox/Bosses.txt", "https://dredge.wiki.gg/wiki/Aberrations\n")
        wait_for(lambda: arrived)
        with open(self.root + "/DREDGE/links.txt") as fh:
            self.assertEqual(fh.read(), "Bosses https://dredge.wiki.gg/wiki/Aberrations\n")
        self.assertEqual((arrived[0]["kind"], arrived[0]["name"]), ("link", "Bosses"))

    def test_without_a_game_in_front_the_last_played_one_gets_it_and_another_can_be_picked(self):
        box, arrived = self.inbox(Now(kind="idle"), History(("steam/10", "Hades"), ("esde:snes/ct.sfc", "Chrono Trigger (USA)")))
        touch(self.root + "/Inbox/notes.md", "# Tips")
        wait_for(lambda: arrived)
        self.assertEqual(arrived[0]["title"], "Hades")
        self.assertTrue(os.path.exists(self.root + "/Hades/notes.md"))
        self.assertEqual([g["title"] for g in box.games()], ["Hades", "Chrono Trigger (USA)"])
        self.assertTrue(box.moveTo("esde:snes/ct.sfc", "Chrono Trigger (USA)"))
        self.assertTrue(os.path.exists(self.root + "/Chrono Trigger/notes.md"))
        self.assertFalse(os.path.exists(self.root + "/Hades/notes.md"))

    def test_a_moved_link_leaves_the_other_links(self):
        box, arrived = self.inbox()
        touch(self.root + "/DREDGE/links.txt", "Old https://example.com/old\n")
        touch(self.root + "/Inbox/new.url", "[InternetShortcut]\nURL=https://example.com/new\n")
        wait_for(lambda: arrived)
        self.assertTrue(box.moveTo("steam/10", "Hades"))
        with open(self.root + "/DREDGE/links.txt") as fh:
            self.assertEqual(fh.read(), "Old https://example.com/old\n")
        with open(self.root + "/Hades/links.txt") as fh:
            self.assertEqual(fh.read(), "new https://example.com/new\n")

    def test_the_existing_folder_of_a_game_is_used_and_names_do_not_clash(self):
        os.makedirs(self.root + "/1562430")
        touch(self.root + "/1562430/Map.pdf", "old")
        box, arrived = self.inbox()
        touch(self.root + "/Inbox/Map.pdf", "new")
        wait_for(lambda: arrived)
        self.assertTrue(os.path.exists(self.root + "/1562430/Map (2).pdf"))


if __name__ == "__main__":
    unittest.main()
