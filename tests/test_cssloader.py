import json, os, tempfile, unittest

from armadalive import cssloader

GOOD = {"accent": "#a97be0", "bg": "#000000", "card": "#161616", "text": "#ffffff"}


class CssLoaderExport(unittest.TestCase):
    def test_writes_theme_and_css(self):
        with tempfile.TemporaryDirectory() as root:
            folder = cssloader.write(GOOD, root)
            theme = json.load(open(os.path.join(folder, "theme.json")))
            self.assertEqual(theme["inject"], {"shared.css": ["SP", "QuickAccess.*", "MainMenu.*"]})
            self.assertIn("--gpColor-Blue: #a97be0;", open(os.path.join(folder, "shared.css")).read())

    def test_bad_colour_writes_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(cssloader.write({**GOOD, "accent": "red; x"}, root), "")
            self.assertEqual(os.listdir(root), [])


if __name__ == "__main__":
    unittest.main()
