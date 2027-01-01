import json, os, tempfile, threading, unittest
from unittest import mock

from tests.common import runtime_object, touch, wait_for
from PySide6.QtGui import QImage
from armadalive import guides

LIST_PAGE = """<html><body>
<div data-panel="{}" role="button" id="sharedfile_111_1" class="workshopItemCollectionContainer">
  <a class="workshopItemCollection" href="https://steamcommunity.com/sharedfiles/filedetails/?id=111">
    <img class="workshopItemPreviewImage" src="https://images.steamusercontent.com/ugc/1/A/?imw=200&amp;imh=200">
    <img class="fileRating" src="https://community.akamai.steamstatic.com/public/images/sharedfiles/4-star.png?v=2" />
    <div class="workshopItemTitle">Full guide</div>
    <div class="workshopItemAuthorLine">by&nbsp;<span class="workshopItemAuthorName">Fisher</span></div>
  </a>
  <script>SharedFileBindMouseHover( "sharedfile_111_1", false, {"id":"111","title":"Full guide &amp; maps","description":"Everything.","appid":1} );</script>
</div>
<div data-panel="{}" role="button" id="sharedfile_222_1" class="workshopItemCollectionContainer">
  <div class="workshopItemTitle">Second</div>
  <script>SharedFileBindMouseHover( "sharedfile_222_1", false, {"id":"222","title":"Second","description":"","appid":1} );</script>
</div>
</body></html>"""

GUIDE_PAGE = """<html><body>
<div class="guideTop"><div class="workshopItemTitle">Full guide</div><div class="guideAuthors">By Fisher</div>
<div class="guideTopDescription" id="highlightContent">All of it.</div></div>
<div class="guideSubSectionSelection"><div class="guideSubSectionSelectionLink">Story</div></div>
<div class="guide subSections">
  <div class="subSection detailBox" id="1">
    <div class="subSectionTitle">Story</div>
    <div class="subSectionDesc"><b>The Key</b><br><a href="https://images.steamusercontent.com/ugc/9/K/" class="modalContentLink"><img src="https://images.steamusercontent.com/ugc/9/K/" class="sharedFilePreviewImage sizeThumb inline"></a><br>Collect the key.
    <span class="bb_spoiler"><span>The mayor did it</span></span><div class="bb_h2">Maps</div>
    <img src="https://images.steamusercontent.com/ugc/9/M/" class="sharedFilePreviewImage sizeFull inline">
    See <a class="bb_link" href="https://steamcommunity.com/sharedfiles/filedetails/?id=333">the other guide</a>.
    <div class="sharedFilePreviewYouTubeVideo">video</div></div>
  </div>
</div>
<div class="commentthread">Not part of the guide</div>
</body></html>"""


def png(path, width=40, height=20):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    image.save(path, "PNG")
    with open(path, "rb") as fh:
        return fh.read()


class Parsing(unittest.TestCase):
    def test_steam_list_reads_id_title_author_rating_and_preview(self):
        found = guides.steam_list(LIST_PAGE)
        self.assertEqual([g["id"] for g in found], ["steam:111", "steam:222"])
        first = found[0]
        self.assertEqual((first["title"], first["desc"], first["author"], first["rating"]), ("Full guide & maps", "Everything.", "Fisher", 4))
        self.assertTrue(first["preview"].startswith("https://images.steamusercontent.com/ugc/1/A/?imw=200&imh=200"))

    def test_steam_guide_keeps_the_guide_and_nothing_around_it(self):
        doc = guides.steam_guide(GUIDE_PAGE)
        self.assertEqual((doc["title"], doc["author"]), ("Full guide", "Fisher"))
        kinds = [b["kind"] for b in doc["blocks"]]
        self.assertEqual(kinds, ["text", "h", "text", "img", "text", "h", "img", "text"])
        self.assertEqual(doc["blocks"][0]["text"], "All of it.")
        self.assertEqual((doc["blocks"][1]["text"], doc["blocks"][1]["level"]), ("Story", 1))
        thumb, full = doc["blocks"][3], doc["blocks"][6]
        self.assertEqual((thumb["size"], full["size"]), ("thumb", "full"))
        self.assertIn("imw=1280", full["src"])          # Steam resizes its pictures for the screen
        text = " ".join(b.get("text", "") for b in doc["blocks"])
        self.assertNotIn("<a href", doc["blocks"][2]["text"])   # the link around a picture does not stay behind empty
        self.assertIn('<span style="SPOILER">', text)
        self.assertTrue(any(b.get("spoiler") for b in doc["blocks"]))
        self.assertIn('href="https://steamcommunity.com/sharedfiles/filedetails/?id=333"', text)
        self.assertNotIn("video", text)
        self.assertNotIn("Not part of the guide", text)
        self.assertEqual((doc["blocks"][5]["text"], doc["blocks"][5]["level"]), ("Maps", 2))

    def test_web_page_reads_the_article_without_menus_and_keeps_preformatted_text(self):
        page = b"""<html><head><title>Tips &amp; tricks</title><script>var x = 1;</script></head><body><nav>Menu</nav>
            <article><h2>Start <b>here</b></h2><p>One <i>two</i> three</p><pre>  a\n    b</pre><ul><li>x<li>y</ul>
            <span class="mw-editsection">[edit]</span><img src="/map.png"><img src="/pixel.gif" width="1" height="1"></article>
            <footer>Legal</footer></body></html>"""
        doc = guides.web_page(page, "text/html; charset=utf-8", "https://example.com/wiki/Game")
        self.assertEqual(doc["title"], "Tips & tricks")
        self.assertEqual([b["kind"] for b in doc["blocks"]], ["h", "text", "pre", "text", "img"])
        self.assertEqual(doc["blocks"][0]["text"], "Start here")
        self.assertEqual(doc["blocks"][1]["text"], "<p>One <i>two</i> three</p>")
        self.assertEqual(doc["blocks"][2]["text"], "  a\n    b")
        self.assertEqual(doc["blocks"][3]["text"], "<ul><li>x</li><li>y</li></ul>")
        self.assertEqual(doc["blocks"][4]["src"], "https://example.com/map.png")
        self.assertNotIn("Menu", json.dumps(doc))
        self.assertNotIn("Legal", json.dumps(doc))
        self.assertNotIn("[edit]", json.dumps(doc))

    def test_long_text_is_split_and_open_tags_continue_in_the_next_block(self):
        words = " ".join(f"word{i}" for i in range(3000))
        blocks, _ = guides.html_blocks(f"<ul><li><b>{words}</b></li></ul>")
        self.assertGreater(len(blocks), 2)
        for block in blocks:
            self.assertTrue(block["text"].startswith("<ul><li><b>"), block["text"][:30])
            self.assertTrue(block["text"].endswith("</b></li></ul>"), block["text"][-30:])
        self.assertEqual(" ".join(guides.plain_text(b) for b in blocks).split(), words.split())

    def test_nothing_is_lost_in_long_text_without_spaces(self):
        text = "x" * 7000 + " end"
        self.assertEqual("".join(guides._pieces(text, 2500)), text)
        self.assertEqual(max(map(len, guides._pieces(text, 2500))), 2500)

    def test_markdown_is_split_at_headings_outside_code(self):
        blocks = guides.markdown_blocks("# Start\nIntro\n\n```\n# not a heading\n```\n## Part two ##\nMore")
        self.assertEqual([(b["kind"], b["text"]) for b in blocks],
                         [("h", "Start"), ("md", "Intro\n\n```\n# not a heading\n```"), ("h", "Part two"), ("md", "More")])
        self.assertEqual(blocks[2]["level"], 2)

    def test_plain_text_comes_in_pieces_cut_at_blank_lines(self):
        text = "\n".join(f"line {i}" if i % 10 else "" for i in range(1, 101))
        blocks = guides.text_blocks(text)
        self.assertGreater(len(blocks), 2)
        self.assertTrue(all(b["kind"] == "pre" and len(b["text"].split("\n")) <= 40 for b in blocks))
        self.assertEqual("".join(b["text"] for b in blocks).count("line"), 90)

    def test_link_files(self):
        with tempfile.TemporaryDirectory() as d:
            touch(f"{d}/a.url", "[InternetShortcut]\nURL=https://example.com/guide?x=1\n")
            touch(f"{d}/b.webloc", '<plist><dict><key>URL</key><string>https://example.com/b&amp;c</string></dict></plist>')
            self.assertEqual(guides.read_link_file(f"{d}/a.url"), "https://example.com/guide?x=1")
            self.assertEqual(guides.read_link_file(f"{d}/b.webloc"), "https://example.com/b&c")

    def test_steam_links_open_in_the_reader_and_nothing_else_does(self):
        g = guides.Guides.__new__(guides.Guides)
        self.assertEqual(guides.Guides.guideLink(g, "https://steamcommunity.com/sharedfiles/filedetails/?id=42&searchtext="), "steam:42")
        self.assertEqual(guides.Guides.guideLink(g, "https://example.com/?id=42"), "")


class LocalGuides(unittest.TestCase):
    def test_folders_match_the_title_loosely_or_the_app_id(self):
        with tempfile.TemporaryDirectory() as root:
            touch(f"{root}/Chrono Trigger/walkthrough.txt", "x")
            touch(f"{root}/chrono-trigger (usa)/map.png", "x")
            touch(f"{root}/1562430/notes.md", "x")
            touch(f"{root}/Chrono Cross/other.txt", "x")
            touch(f"{root}/Chrono Trigger - Endings.pdf", "x")
            touch(f"{root}/Chrono Trigger/.hidden.txt", "x")
            touch(f"{root}/Chrono Trigger/links.txt", "Wiki https://example.com/ct\nnot a link\nhttps://example.com/faq\n")
            touch(f"{root}/Chrono Trigger/site.url", "[InternetShortcut]\nURL=https://example.com/site\n")
            touch(f"{root}/Chrono Trigger/readme.doc", "x")
            found = guides.local_guides("Chrono Trigger (USA) [!]", root=root)
            self.assertEqual([(e["title"], e["kind"]) for e in found],
                             [("Wiki", "url"), ("example.com/faq", "url"), ("site", "url"), ("walkthrough", "txt"),
                              ("map", "image"), ("Chrono Trigger - Endings", "pdf")])
            self.assertEqual(found[0]["id"], "url:https://example.com/ct")
            self.assertEqual([e["title"] for e in guides.local_guides("DREDGE", "1562430", root)], ["notes"])

    def test_folder_name_is_safe(self):
        self.assertEqual(guides.folder_name('Zelda: Breath of the Wild (EU) [v1.6]'), "Zelda Breath of the Wild")
        self.assertEqual(guides.folder_name("a/b"), "a b")
        self.assertEqual(guides.folder_name(""), "Game")

    def test_only_steam_app_ids_get_steam_guides(self):
        self.assertEqual(guides.steam_appid("steam/1562430"), "1562430")
        self.assertEqual(guides.steam_appid("steam/3898145743"), "")     # a non-Steam shortcut
        self.assertEqual(guides.steam_appid("esde:snes/Chrono.sfc"), "")


class Loading(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        patches = [mock.patch.object(guides, "CACHE", self.dir.name + "/cache"),
                   mock.patch.object(guides, "STATE", self.dir.name + "/config/guides.json"),
                   mock.patch.dict(os.environ, {"ARMADALIVE_GUIDES_DIR": self.dir.name + "/Guides"})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.settle)    # runs before the patches stop: no job of this test reaches the next one

    def settle(self):
        guides._JOBS.join()
        guides._PICTURES.join()

    def test_a_steam_guide_is_fetched_once_and_then_read_offline(self):
        calls = []

        def fetch(url, limit=guides.PAGE_LIMIT, timeout=15):
            calls.append(url)
            return GUIDE_PAGE.encode(), "text/html; charset=UTF-8"

        with mock.patch.object(guides, "fetch", side_effect=fetch):
            first = guides.load("steam:111")
        with mock.patch.object(guides, "fetch", side_effect=OSError("offline")):
            again = guides.load("steam:111")
            self.assertTrue(guides.is_saved("steam:111"))
            with self.assertRaises(OSError):
                guides.load("steam:111", refresh=True)
        self.assertEqual(len(calls), 1)
        self.assertIn("id=111", calls[0])
        self.assertEqual(first["blocks"], again["blocks"])
        self.assertEqual(again["title"], "Full guide")

    def test_pictures_are_kept_with_their_size(self):
        data = png(self.dir.name + "/src.png", 64, 32)
        doc = dict(blocks=[dict(kind="text", text="x"), dict(kind="img", src="https://example.com/a.png", size="full")])
        seen = []
        with mock.patch.object(guides, "fetch", return_value=(data, "image/png")):
            guides.download_images("url:https://example.com/", doc, lambda: False, lambda *a: seen.append(a))
        self.assertEqual(len(seen), 1)
        row, url, width, height = seen[0]
        self.assertEqual((row, width, height), (1, 64, 32))
        self.assertTrue(url.startswith("file://") and os.path.exists(url[7:]))
        self.assertEqual(guides.cached_doc("url:https://example.com/")["blocks"][1]["w"], 64)

    def test_a_web_link_that_is_a_pdf_is_kept_as_a_pdf(self):
        with mock.patch.object(guides, "fetch", return_value=(b"%PDF-1.4 ...", "application/octet-stream")):
            doc = guides.load("url:https://example.com/guide.pdf")
        self.assertEqual(doc["kind"], "pdf")
        self.assertTrue(os.path.exists(doc["pdf"][len("file://"):]))

    def test_local_files(self):
        root = self.dir.name + "/Guides/Game"
        touch(f"{root}/a.md", "# One\ntext")
        touch(f"{root}/b.html", "<html><head><title>Page</title></head><body><h1>Hi</h1><img src='map.png'></body></html>")
        touch(f"{root}/c.txt", "plain\n")
        self.assertEqual([b["kind"] for b in guides.load("file:" + root + "/a.md")["blocks"]], ["h", "md"])
        html = guides.load("file:" + root + "/b.html")
        self.assertEqual((html["title"], html["blocks"][1]["src"]), ("Page", "file://" + root + "/map.png"))
        self.assertEqual(guides.load("file:" + root + "/c.txt")["blocks"], [dict(kind="pre", text="plain")])
        self.assertEqual(guides.load("file:" + root + "/d.pdf")["kind"], "pdf")
        self.assertFalse(guides.is_saved("file:" + root + "/a.md"))    # your own files are read where they are

    def test_prune_removes_the_least_recently_read_guides(self):
        for i, gid in enumerate(("steam:1", "steam:2", "steam:3")):
            folder = guides._guide_dir(gid)
            touch(folder + "/doc.json", "x" * 1000)
            os.utime(folder, (1000 + i, 1000 + i))
        guides.prune(keep=("steam:1",), limit=2100)
        self.assertEqual([guides.is_saved(g) for g in ("steam:1", "steam:2", "steam:3")], [True, False, True])

    def test_the_worker_runs_at_the_lowest_priority(self):
        seen = []

        def probe():
            guides._lowest_priority()
            seen.append((os.getpriority(os.PRIO_PROCESS, threading.get_native_id()), os.sched_getscheduler(threading.get_native_id())))
        thread = threading.Thread(target=probe)
        thread.start()
        thread.join()
        self.assertEqual(seen, [(19, os.SCHED_IDLE)])     # only that thread: the rest of the app keeps its priority


class Backend(Loading):
    def test_list_reading_place_and_reopening(self):
        root = self.dir.name + "/Guides/DREDGE"
        touch(f"{root}/notes.md", "# A\none\n# B\ntwo three")
        with (mock.patch.object(guides, "fetch", side_effect=OSError("offline")),
              runtime_object(guides.Guides()) as g):
            g.show("steam/1562430", "DREDGE")
            wait_for(lambda: g.list.get("steamState") == "offline")
            self.assertEqual([e["title"] for e in g.list["local"]], ["notes"])
            self.assertEqual(g.list["folder"], root)
            gid = g.list["local"][0]["id"]

            g.open(gid)
            wait_for(lambda: g.doc.get("state") == "ok")
            self.assertEqual(g.blocks.rowCount(), 4)
            self.assertEqual([t["title"] for t in g.doc["toc"]], ["A", "B"])
            self.assertEqual(g.find("three", 0), 3)
            self.assertEqual(g.find("one", 2), 1)       # round the end, back to the top
            self.assertEqual(g.find("nothing", 0), -1)
            g.keepPlace(gid, 2, 40, 0)
            g.setFontSize(99)
            self.assertEqual(g.fontSize, 28)
            g.flush()
            with open(guides.STATE) as fh:
                saved = json.load(fh)
            self.assertEqual((saved["positions"][gid]["index"], saved["positions"][gid]["offset"]), (2, 40))
            self.assertEqual(saved["last"], {"steam/1562430": gid})

        # the next time the page comes up, the guide opens again where it was left
        with (mock.patch.object(guides, "fetch", side_effect=OSError("offline")),
              runtime_object(guides.Guides()) as g):
            g.show("steam/1562430", "DREDGE")
            wait_for(lambda: g.doc.get("state") == "ok")
            self.assertEqual((g.doc["id"], g.doc["index"], g.doc["offset"]), (gid, 2, 40))
            wait_for(lambda: g.list.get("steamState") == "offline")
            self.assertEqual(g.list["local"][0]["progress"], 75)
            g.close()                                   # Back: the list, and it stays the list
            self.assertEqual(g.doc["id"], "")
            g.flush()
            with open(guides.STATE) as fh:
                self.assertEqual(json.load(fh)["last"], {})

    def test_steam_list_is_cached_and_a_new_game_closes_the_guide(self):
        pages = []

        def fetch(url, limit=guides.PAGE_LIMIT, timeout=15):
            pages.append(url)
            return (LIST_PAGE if "/guides/" in url else GUIDE_PAGE).encode(), "text/html"

        with mock.patch.object(guides, "fetch", side_effect=fetch), runtime_object(guides.Guides()) as g:
            g.show("steam/10", "Game")
            wait_for(lambda: g.list.get("steamState") == "ok" and len(g.list["steam"]) == 2)
            self.assertFalse(g.list["folderExists"])
            self.assertTrue(g.makeFolder().endswith("/Guides/Game"))
            self.assertTrue(g.list["folderExists"])
            g.open("steam:111")
            wait_for(lambda: g.doc.get("state") == "ok")
            g.show("esde:snes/Other.sfc", "Other")
            self.assertEqual(g.doc["id"], "")
            wait_for(lambda: g.list.get("steamState") == "" and g.list["folder"].endswith("/Other"))
            g.show("steam/10", "Game")
            wait_for(lambda: g.doc.get("state") == "ok")      # Game's guide was open when it was left
            wait_for(lambda: g.list.get("steamState") == "ok")
            self.assertTrue(g.list["steam"][0]["saved"])
        self.assertEqual(sum("/guides/" in p for p in pages), 1)   # the second visit used the kept list

    def test_an_empty_steam_answer_is_asked_again_never_kept_and_can_be_retried(self):
        # Steam sometimes sends the guide page of a game without any guide in it (DREDGE on the Thor, 1 Jan 2027)
        empty = LIST_PAGE.replace("SharedFileBindMouseHover", "Nothing")
        answers = [empty, empty, empty, empty, LIST_PAGE]
        calls = []

        def fetch(url, limit=guides.PAGE_LIMIT, timeout=15):
            calls.append(url)
            return answers.pop(0).encode(), "text/html"

        with (mock.patch.object(guides, "fetch", side_effect=fetch), mock.patch.object(guides.time, "sleep"),
              runtime_object(guides.Guides()) as g):
            g.show("steam/1562430", "DREDGE")
            wait_for(lambda: g.list.get("steamState") == "empty")
            self.assertEqual(len(calls), 2)                  # asked once more after a pause
            self.assertFalse(os.path.exists(os.path.join(guides.CACHE, "list-1562430.json")))
            g.show("steam/1562430", "DREDGE")               # nothing kept: the page asks again when it comes back
            wait_for(lambda: len(calls) == 4 and g.list.get("steamState") == "empty")
            g.refreshList()                                 # Try again
            self.assertEqual(g.list["steamState"], "loading")
            wait_for(lambda: g.list.get("steamState") == "ok")
            self.assertEqual(len(g.list["steam"]), 2)

    def test_a_kept_empty_list_is_not_trusted(self):
        touch(os.path.join(guides.CACHE, "list-10.json"), json.dumps(dict(t=9e12, guides=[])))
        with (mock.patch.object(guides, "fetch", return_value=(LIST_PAGE.encode(), "text/html")),
              runtime_object(guides.Guides()) as g):
            g.show("steam/10", "Game")
            wait_for(lambda: g.list.get("steamState") == "ok" and len(g.list["steam"]) == 2)

    def test_the_list_does_not_wait_for_pictures(self):
        release = threading.Event()
        data = png(self.dir.name + "/p.png")
        page = GUIDE_PAGE.encode()

        def fetch(url, limit=guides.PAGE_LIMIT, timeout=15):
            if "images.steamusercontent.com" in url:
                release.wait(5)                              # a very slow picture server
                return data, "image/png"
            return (LIST_PAGE.encode() if "/guides/" in url else page), "text/html"

        with mock.patch.object(guides, "fetch", side_effect=fetch), runtime_object(guides.Guides()) as g:
            try:
                g.show("steam/10", "Game")
                g.open("steam:111")
                wait_for(lambda: g.doc.get("state") == "ok")
                g.refreshList()
                wait_for(lambda: g.list.get("steamState") == "ok" and len(g.list["steam"]) == 2)
            finally:
                release.set()
                self.settle()

    def test_a_guide_that_cannot_be_fetched_says_so(self):
        with mock.patch.object(guides, "fetch", side_effect=OSError("offline")), runtime_object(guides.Guides()) as g:
            g.show("steam/10", "Game")
            g.open("steam:999")
            wait_for(lambda: g.doc.get("state") == "error")


if __name__ == "__main__":
    unittest.main()
