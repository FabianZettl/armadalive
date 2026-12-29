"""Accent colours from outside the theme: picked from a picture, so the theme "Follow game" can take the colours of what the top
screen shows, and read from Steam's own interface, so the accent can follow Steam and the Decky CSS Loader theme in use."""
import re, weakref
from collections import OrderedDict

from PySide6.QtCore import QObject, Property, QRunnable, QSize, QThreadPool, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QColor, QImage, QImageReader
from shiboken6 import isValid

from . import steamui


def accent_of(image):
    """The colour that stands out most: pixels weighted by saturation x brightness, then lifted so text on it stays readable.
    Returns RRGGBB, or "" for a picture without colour."""
    small = image.scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    total = r = g = b = 0.0
    for y in range(24):
        for x in range(24):
            c = QColor(small.pixel(x, y))
            w = (c.hsvSaturationF() * c.valueF()) ** 2
            total, r, g, b = total + w, r + w * c.redF(), g + w * c.greenF(), b + w * c.blueF()
    if total < 0.5:
        return ""
    c = QColor.fromRgbF(r / total, g / total, b / total)
    c = QColor.fromHsvF(max(c.hueF(), 0.0), max(c.saturationF(), 0.55), max(c.valueF(), 0.8))
    return c.name()[1:]


def _read_accent(url):
    path = QUrl(url).toLocalFile()
    if not path:
        return ""
    reader = QImageReader(path)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 96:
        reader.setScaledSize(size.scaled(QSize(96, 96), Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
    image = reader.read()
    return "" if image.isNull() else accent_of(image)


class _AccentJob(QRunnable):
    def __init__(self, generation, url, complete):
        super().__init__()
        self.generation, self.url, self.complete = generation, url, complete

    def run(self):
        try:
            color = _read_accent(self.url)
        except Exception:
            color = ""
        self.complete.emit(self.generation, self.url, color)


class Palette(QObject):
    changed = Signal()
    _completed = Signal(int, str, str)

    def __init__(self):
        super().__init__()
        self._cache = OrderedDict()
        self._color = self._url = ""
        self._active = False
        self._generation = 0
        self._running = False
        self._completed.connect(self._finish, Qt.ConnectionType.QueuedConnection)

    @Property(str, notify=changed)
    def color(self):
        return self._color

    def _publish(self, color):
        if color != self._color:
            self._color = color
            self.changed.emit()

    @Slot(str, bool)
    def request(self, url, active):
        if (url, active) == (self._url, self._active):
            return
        self._url, self._active = url, active
        self._generation += 1
        self._update()

    def _update(self):
        if not self._active:
            return
        if not self._url:
            self._publish("")
        elif self._url in self._cache:
            self._cache.move_to_end(self._url)
            self._publish(self._cache[self._url])
        elif not self._running:
            self._running = True
            # While this job runs, request() only remembers the latest desired URL.
            QThreadPool.globalInstance().start(_AccentJob(self._generation, self._url, self._completed))

    @Slot(int, str, str)
    def _finish(self, generation, url, color):
        self._running = False
        if color:
            self._cache[url] = color
            self._cache.move_to_end(url)
            if len(self._cache) > 128:
                self._cache.popitem(last=False)
        if generation == self._generation:
            self._publish(color)
        else:
            self._update()


# Steam's accent is the CSS variable --gpColor-Blue (CSS Loader themes override it); Steam's own value when nothing sets it.
STEAM_BLUE = "1a9fff"
# Read-only: a hidden element takes the variable as its colour and Steam's browser turns whatever the theme wrote (hsla, rgb,
# a name) into rgb(...). Nothing on Steam's page is changed; the element is removed at once.
STEAM_ACCENT_JS = """(() => {
  const el = document.createElement("div");
  el.style.cssText = "display:none;color:var(--gpColor-Blue, #%s)";
  (document.body || document.documentElement).appendChild(el);
  const color = getComputedStyle(el).color;
  el.remove();
  return color;
})()""" % STEAM_BLUE
_RGB = re.compile(r"^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*(?:[,/]\s*[\d.]+%?\s*)?\)$")


def css_rgb(text):
    """rgb(r, g, b) or rgba(...) as Chromium writes a computed colour -> RRGGBB, or "" for anything else (the alpha is ignored)."""
    m = _RGB.match(text.strip()) if isinstance(text, str) else None
    if not m:
        return ""
    values = [float(v) for v in m.groups()]
    if any(v > 255 for v in values):
        return ""
    return "".join("%02x" % round(v) for v in values)


def steam_accent_target(pages):
    """The page whose styles a CSS Loader theme changes: Big Picture, else the Quick Access menu, else SharedJSContext (no theme
    there, but Steam's own accent)."""
    def find(match):
        for page in pages:
            if isinstance(page, dict) and page.get("type") == "page" and match(str(page.get("title", ""))):
                url = page.get("webSocketDebuggerUrl")
                if isinstance(url, str) and url:
                    return url
        return None
    return (steamui._target(pages) or find(lambda title: title.startswith("QuickAccess"))
            or steamui._target(pages, shared=True))


class SteamAccent(QObject):
    """Steam's accent colour (and so the CSS Loader theme's), for the setting "Accent from Steam".

    ArmadaLive runs for the whole session, so Steam may start after it, restart, or get another theme meanwhile. While active it
    reads the colour at once, then again every REFRESH_MS, and every RETRY_MS while Steam does not answer. Each read is one
    request for the page list and one short evaluate on Steam's debugging port. Until Steam has answered once the colour is
    Steam's own blue; after that a missing answer (Steam restarting) keeps the last colour."""
    changed = Signal()
    REFRESH_MS = 30000
    RETRY_MS = 5000

    def __init__(self, script=None, parse=None, refresh=None):
        """script, parse, refresh: what to read from Steam, how to read the answer, how often; the accent by default."""
        super().__init__()
        self._script, self._parse = script or STEAM_ACCENT_JS, parse or css_rgb
        self.REFRESH_MS = refresh or self.REFRESH_MS
        self._color = ""
        self._active = self._busy = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.refresh)

    @Property(str, notify=changed)
    def color(self):
        return self._color or STEAM_BLUE

    @Slot(bool)
    def setActive(self, on):
        """On while the setting is on and the window is shown; turning it on reads at once (coming back to the app refreshes)."""
        self._active = bool(on)
        if self._active:
            self.refresh()
        else:
            self._timer.stop()

    @Slot()
    def refresh(self):
        if not self._active or self._busy:
            return
        self._busy = True
        self._timer.stop()
        owner = weakref.ref(self)

        def done(value):
            if (accent := owner()) is not None and isValid(accent):
                accent._finish(value)

        steamui.eval_js(self._script, done, timeout=3000, target=steam_accent_target)

    def _finish(self, value):
        self._busy = False
        color = self._parse(value)
        if color and color != self._color:
            self._color = color
            self.changed.emit()
        if self._active:
            self._timer.start(self.REFRESH_MS if color else self.RETRY_MS)


STEAMU_MODE_JS = """(() => {
  try { return window.opener.SteamUIStore.WindowStore.GamepadUIMainWindowInstance.m_BrowserWindow.document.documentElement.dataset.pcvApparence || ""; }
  catch (_) { return document.documentElement.dataset.pcvApparence || ""; }
})()"""



def steamu_look(value):
    """SteamU's look: "clair" (light), "gris" or "noir" (dark); anything else means SteamU is not there."""
    return value if value in ("clair", "gris", "noir") else ""
