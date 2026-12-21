import os, re, unittest

QML = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "armadalive", "qml", "Theme.qml")
KEYS = ("bg", "card", "circle", "border", "text", "muted", "accent")


def themes():
    with open(QML) as f:
        src = f.read()
    groups = re.findall(r'\{ id: "(\w+)", name: "[^"]+"[^}]*\}', src)
    found = {}
    block = src[src.index("readonly property var themes"):]
    block = block[:block.index("\n    })")]
    for m in re.finditer(r"^        (\w+):\s*\{(.*)\}[,]?$", block, re.M):
        body = m.group(2)
        found[m.group(1)] = dict(re.findall(r'(\w+): "([^"]*)"', body))
    return groups, found


def luminance(h):
    r, g, b = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Themes(unittest.TestCase):
    def test_every_theme_has_all_colours_and_a_known_group(self):
        groups, found = themes()
        self.assertGreater(len(found), 40)
        for key, t in found.items():
            for k in KEYS:
                self.assertRegex(t.get(k, ""), r"^#[0-9a-fA-F]{6}$", f"{key}.{k}")
            self.assertIn(t.get("group", groups[0]), groups, key)

    def test_text_can_be_read_on_the_background_and_on_cards(self):
        _, found = themes()
        for key, t in found.items():
            if key == "follow":      # its palette is made from the game's artwork at run time
                continue
            self.assertGreaterEqual(contrast(t["text"], t["bg"]), 3.0, f"{key}: text on background")
            self.assertGreaterEqual(contrast(t["text"], t["card"]), 3.0, f"{key}: text on card")


if __name__ == "__main__":
    unittest.main()


class Styles(unittest.TestCase):
    def test_styles_only_name_known_themes_and_values(self):
        with open(QML) as f:
            src = f.read()
        _, found = themes()
        block = src[src.index("readonly property var styles"):]
        block = block[:block.index("\n    })")]
        entries = re.findall(r"(\w+):\s*\{ ([^}]*) \}", block)
        self.assertGreater(len(entries), 40)
        for key, body in entries:
            self.assertIn(key, found, f"style for unknown theme {key}")
            d = dict(re.findall(r'(\w+): "?([\w]+)"?', body))
            self.assertIn(d.get("shape", "round"), ("round", "pill", "soft", "square", "cut"), key)
            self.assertIn(d.get("pattern", "none"), ("none", "dots", "grid", "scan", "diag", "checker", "stars"), key)
            self.assertIn(d.get("motion", "smooth"), ("smooth", "snappy", "bouncy", "gentle", "steps"), key)
            self.assertIn(d.get("font", ""), ("", "mono", "serif", "pixel", "term", "tech", "round", "fantasy", "hand"), key)
            self.assertIn(d.get("icons", "normal"), ("thin", "normal", "bold", "block", "line", "duo"), key)


def theme_colours(*cases):
    """Theme.apply(name, accent[, outside]) for each "name,accent[,0|1]" case in a QML process of its own (Theme.qml is a singleton and needs a
    graphical application); the accent, the text on it and the background after the colours have faded."""
    import subprocess, sys
    probe = r'''
import sys
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b"""import QtQuick
QtObject {
    function apply(args) { Theme.apply.apply(Theme, args) }
    function read() { return [Theme.accent.toString(), Theme.accentText.toString(), Theme.bg.toString()].join(" ") }
}""", QUrl.fromLocalFile(sys.argv[1] + "/Probe.qml"))
obj = component.create()
assert obj is not None, [e.toString() for e in component.errors()]
for case in sys.argv[2:]:
    obj.apply([v == "1" if v in ("0", "1") else v for v in case.split(",")])
    loop = QEventLoop()
    QTimer.singleShot(900, loop.quit)    # the colours fade over 600 ms
    loop.exec()
    print(obj.read())
'''
    result = subprocess.run([sys.executable, "-c", probe, os.path.dirname(QML)] + list(cases),
                            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return [line.split() for line in result.stdout.split("\n") if line.strip()]


class AccentText(unittest.TestCase):
    def test_no_property_is_named_like_a_signal_handler(self):
        # `property color onAccent: ...` next to `accent` is the handler of accentChanged: the property was never set
        for f in sorted(os.listdir(os.path.dirname(QML))):
            if f.endswith(".qml"):
                with open(os.path.join(os.path.dirname(QML), f)) as fh:
                    self.assertEqual(re.findall(r"\bproperty\s+\w+\s+(on[A-Z]\w*)", fh.read()), [], f)

    def test_text_on_the_accent_is_set_and_readable(self):
        stock, steamos, macos, light_accent = theme_colours("stock,", "steamos,", "macos,", "macos,FABD2F")
        self.assertEqual(stock, ["#a97be0", "#000000", "#000000"])       # dark themes: their background on the accent
        self.assertEqual(steamos, ["#1a9fff", "#0b0f14", "#0b0f14"])
        self.assertEqual(macos[:2], ["#0a6cdb", "#ffffff"])                # light themes: white on a dark accent
        self.assertEqual(light_accent[:2], ["#fabd2f", "#101828"])         # and dark text on a light one

    def test_an_accent_from_steam_gets_text_by_its_brightness(self):
        own_dark, steam_light, steam_dark, light_theme, follow = theme_colours(
            "stock,3b1c5c", "stock,99f8ff,1", "stock,3b1c5c,1", "macos,99f8ff,1", "follow,3b1c5c,1")
        self.assertEqual(own_dark[1], "#000000")                  # a dark swatch of one's own keeps the old look
        self.assertEqual(steam_light, ["#99f8ff", "#000000", "#000000"])   # Colored Toggles' teal: the background on it
        self.assertEqual(steam_dark[:2], ["#3b1c5c", "#ffffff"])  # a dark accent from Steam on a dark theme: white
        self.assertEqual(light_theme[:2], ["#99f8ff", "#101828"])
        self.assertEqual(follow[1], follow[2])                    # "Follow game" makes its own palette
