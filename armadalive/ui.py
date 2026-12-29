"""Look of the app: theme and accent, remembered between runs."""
import os, sys
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from . import cssloader, persistence

CONFIG = os.path.expanduser("~/.config/armadalive/ui.json")


DEFAULTS = dict(theme="stock", accent="", lang="en", animate=True, dim=True, close=True, heat=85, apps=True, ledFollow=True, onboarded=True, scale=100, keyboardPad=True, steamKeyboard=False, swipe=True, steamAccent=False)

SCALES = (100, 125, 150, 175)   # shortcut: four fixed steps, a free slider is not worth it until someone asks


def saved_scale():
    """The saved interface size, read before Qt starts (QT_SCALE_FACTOR only counts at start)."""
    scale = persistence.read_json(CONFIG, validate_settings, {}).get("scale", 100)
    return scale if scale in SCALES else 100


def validate_settings(saved):
    # The ordinary reader accepts object members and normalizes unusable values.
    # Backup must preserve those compatible values, including optional fields.
    return isinstance(saved, dict)


class UiSettings(persistence.OwnerWriter, QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._scale_restart_deferred = False
        saved = persistence.read_json(CONFIG, validate_settings, {})
        # saved values win over the defaults; keys we do not know are dropped
        self._s = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
        if self._s["heat"] and not isinstance(self._s["heat"], (int, float)):
            self._s["heat"] = DEFAULTS["heat"]
        if not saved:      # a fresh install (no settings yet) gets the first-run setup; an install that already has settings does not
            self._s["onboarded"] = False

    @Property("QVariant", notify=changed)
    def state(self):
        return self._s

    def _save(self):
        persistence.write_json(CONFIG, self._s, follow_symlinks=True, require_writable=True, allow_nan=True)
        self.changed.emit()

    @Slot(str)
    def setTheme(self, key):
        if self._writes_paused:
            return
        self._s["theme"] = key
        self._s["accent"] = ""  # a new theme starts with its own accent
        self._save()

    @Slot(str)
    def applyFont(self, family):
        """The app's font for every text that sets no family of its own (the theme's `font`); an empty name goes back to the system's."""
        import glob
        from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
        if QGuiApplication.instance() is None:
            return
        if not hasattr(self, "_fonts"):    # the fonts that ship with the app (armadalive/fonts)
            self._fonts = [QFontDatabase.addApplicationFont(f) for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "*.ttf")))]
        if not hasattr(self, "_base_font"):
            self._base_font = QGuiApplication.font()
        font = QFont(self._base_font)
        if family:
            font.setFamily(family)
        QGuiApplication.setFont(font)

    @Slot(bool)
    def setOnboarded(self, done):
        """Whether the first-run setup has been gone through (false shows it again)."""
        if self._writes_paused:
            return
        self._s["onboarded"] = bool(done)
        self._save()

    @Slot(bool)
    def setLedFollow(self, on):
        """The stick LEDs take the theme's accent colour (until the user picks a colour of their own)."""
        if self._writes_paused:
            return
        self._s["ledFollow"] = bool(on)
        self._save()

    @Slot(bool)
    def setDim(self, on):
        if self._writes_paused:
            return
        self._s["dim"] = bool(on)
        self._save()

    @Slot(bool)
    def setKeyboardPad(self, on):
        """Whether the Keyboard page has a trackpad in its corner."""
        if self._writes_paused:
            return
        self._s["keyboardPad"] = bool(on)
        self._save()

    @Slot(bool)
    def setSwipe(self, on):
        """Whether sliding over the letters of the Keyboard page types a word."""
        if self._writes_paused:
            return
        self._s["swipe"] = bool(on)
        self._save()

    @Slot(bool)
    def setSteamKeyboard(self, on):
        """Whether the Keyboard page opens whenever Steam wants to show its own on-screen keyboard."""
        if self._writes_paused:
            return
        self._s["steamKeyboard"] = bool(on)
        self._save()

    @Slot(bool)
    def setApps(self, on):
        if self._writes_paused:
            return
        self._s["apps"] = bool(on)
        self._save()

    @Slot(int)
    def setHeat(self, degrees):
        if self._writes_paused:
            return
        if degrees in (0, 80, 85, 90):    # 0 = no warning
            self._s["heat"] = degrees
            self._save()

    @Slot(bool)
    def setClose(self, on):
        if self._writes_paused:
            return
        self._s["close"] = bool(on)
        self._save()

    @Slot(bool)
    def setAnimate(self, on):
        if self._writes_paused:
            return
        self._s["animate"] = bool(on)
        self._save()

    @Slot(int)
    def setScale(self, percent):
        """Interface size in percent (Qt reads it at start, so the app starts over to apply it)."""
        if not self._writes_paused and percent in SCALES and percent != self._s["scale"]:
            self._s["scale"] = percent
            self._save()
            QTimer.singleShot(600, self._restart_for_scale)

    def _restart_for_scale(self):
        if self._writes_paused:
            # Let the backup finish, or restart the restored app itself.
            self._scale_restart_deferred = True
            return
        os.execv(sys.executable, sys.orig_argv)

    def resumeWrites(self):
        super().resumeWrites()
        if self._scale_restart_deferred:
            self._scale_restart_deferred = False
            QTimer.singleShot(600, self._restart_for_scale)

    @Slot(str)
    def setLang(self, lang):
        if self._writes_paused:
            return
        if lang in ("en", "de"):
            self._s["lang"] = lang
            self._save()

    @Slot(str)
    def setAccent(self, rgb):
        """A colour of the user's own; it replaces the accent from Steam."""
        if self._writes_paused:
            return
        self._s["accent"] = rgb if len(rgb) == 6 else ""
        self._s["steamAccent"] = False
        self._save()

    @Slot(bool)
    def setSteamAccent(self, on):
        """The accent follows Steam's interface and so the Decky CSS Loader theme in use (palette.SteamAccent); off = the theme's own or the picked one."""
        if self._writes_paused:
            return
        self._s["steamAccent"] = bool(on)
        self._save()

    @Slot("QVariant", result=bool)
    def exportCssLoader(self, colors):
        """Writes the colours as a CSS Loader theme in ~/homebrew/themes (turn it on in CSS Loader); False if the folder is not writable."""
        try:
            return bool(cssloader.write(dict(colors)))
        except OSError:
            return False
