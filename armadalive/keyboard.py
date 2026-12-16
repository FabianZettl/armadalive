"""The Keyboard page: a virtual US keyboard for the session on the top screen, typed on by several fingers at once.

How touches become keys (the key under the finger counts when it lifts or the next key goes down, modifiers for one key or locked with a
double tap, repeating Backspace and arrows, more characters behind a held key) is adapted from Thor Ergo by seekingalphacrawler (MIT, see CREDITS.md). Nothing typed is
logged or saved."""
from collections import deque
import time
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from . import keyboard_layout as layout
from .trackpad import EV_KEY, Virtual

REPEAT_DELAY, REPEAT_INTERVAL = 350, 60    # ms
LONG_PRESS = 300                           # ms until a held key offers the characters behind it; the same as Android's keyboard and Gboard
SLOP = 22                                  # layout units a finger may stray over the edge of its key before the next one counts
DOUBLE_TAP = 0.35                          # s: a second tap on a modifier within this locks it
HOLD = 20                                  # ms a key stays down, so that programs that poll see it
DISCOVERY = 700                            # ms until the session has noticed the new device; keys typed before wait for it
QUEUE = 48
SHIFT, ENTER = layout.MODIFIERS["shift"], 28


class Press:
    def __init__(self, key, mods, caps):
        self.key, self.mods, self.caps = key, mods, caps      # key: the one under the finger now, None beside the keys
        self.x = 0.0
        self.done = False       # typed already, or not to be typed

    @property
    def action(self):
        return self.key["action"] if self.key else ""


class Keyboard(QObject):
    keysChanged = Signal()
    stateChanged = Signal()
    errorChanged = Signal()
    mouse = Signal(str, bool)      # 'left' or 'right' mouse button, down or up
    padToggled = Signal()
    popupChanged = Signal()
    entered = Signal()
    felt = Signal()                # the finger came to another key or character: a light tick

    def __init__(self):
        super().__init__()
        self._page, self._before_fn, self._pad = "abc", "abc", True
        self._keys = layout.build()
        self._mods = dict.fromkeys(layout.MODIFIERS, 0)    # 0 off, 1 for the next key, 2 locked
        self._taps = {}
        self._contacts = {}
        self._error = ""
        self._device, self._queue, self._down = None, deque(), []
        self._output = self._timer(self._pump)
        self._repeat, self._repeating = self._timer(self._again), None
        self._hold, self._held = self._timer(self._open_popup), None        # the press that gets a popup when the time is up
        self._popup, self._popup_press = {}, None

    def _timer(self, slot):
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(slot)
        return timer

    # -- what the page shows

    @Property("QVariantList", notify=keysChanged)
    def keys(self):
        return self._keys

    @Property(str, notify=keysChanged)
    def page(self):
        return self._page

    @Property("QVariantMap", notify=stateChanged)
    def mods(self):
        return dict(self._mods)

    @Property("QStringList", notify=stateChanged)
    def pressed(self):
        return [p.key["id"] for p in self._contacts.values() if p.key]

    @Property("QVariantMap", notify=popupChanged)
    def popup(self):
        """The characters behind the held key: x, y, w, h, chars and which one is selected; empty without one."""
        return self._popup

    @Property(str, notify=errorChanged)
    def error(self):
        return self._error

    @Property(float, constant=True)
    def layoutWidth(self):
        return layout.WIDTH

    @Property(float, constant=True)
    def layoutHeight(self):
        return layout.HEIGHT

    @Property(float, constant=True)
    def padX(self):
        return layout.PAD_X

    @Property(float, constant=True)
    def padY(self):
        return layout.FOOTER

    @Slot(bool)
    def setPad(self, on):
        """Whether the trackpad takes the lower right corner."""
        if on != self._pad:
            self._pad = on
            self._release_contacts()
            self._rebuild()

    def _rebuild(self):
        self._keys = layout.build(self._page, self._pad)
        self.keysChanged.emit()
        self.stateChanged.emit()

    # -- touches, in layout coordinates

    @Slot(int, float, float, result=bool)
    def down(self, finger, x, y):
        """A finger went down; true when there is a key under it."""
        key = layout.hit(self._keys, x, y)
        if key is None or finger in self._contacts:
            return False
        for press in self._contacts.values():      # two thumbs overlap: the older letter is typed first
            if press.action == "text" and not press.done:
                self._finish(press)
                press.done = True
        mods = {name for name, on in self._mods.items() if on}
        for press in self._contacts.values():      # a modifier another finger is holding counts too, like on a real keyboard
            if press.action == "modifier" and key["action"] in ("text", "key"):
                press.done = True
                mods.add(press.key["value"])
        press = self._contacts[finger] = Press(key, mods, self._mods["shift"] == 2)
        if key["action"] == "mouse":
            self.mouse.emit(key["value"], True)
        elif key["action"] == "key" and key["value"] in layout.REPEATS:
            press.done = True
            self._type(press)
            self._repeating = press
            self._repeat.start(REPEAT_DELAY)
        else:
            self._wait(press, x)
        self.stateChanged.emit()
        return True

    @Slot(int, float, float)
    def move(self, finger, x, y):
        press = self._contacts.get(finger)
        if press is None or press.action == "mouse":
            return
        if press is self._popup_press:
            if layout.in_popup(self._popup, press.key, x, y):
                self._select(press, x)
                return
            self._close_popup()         # dragged away: the finger slides over the keys again
            press.key = None
        if press.key and layout.near(press.key, x, y, SLOP):
            return
        if press.done:      # typed when it went down (a repeating key, or overtaken by the next one): sliding off only ends that
            if press is self._repeating:
                self._stop_repeat(press)
                press.key = None
                self.stateChanged.emit()
            return
        key = layout.hit(self._keys, x, y)      # the key the finger lifts from is the one that counts
        if key and key["action"] in ("mouse", "pad"):
            key = None
        if key is not press.key:
            press.key = key
            self._wait(press, x)
            if key:
                self.felt.emit()
            self.stateChanged.emit()

    @Slot(int)
    def up(self, finger):
        press = self._contacts.pop(finger, None)
        if press is None:
            return
        self._stop_repeat(press)
        if press.action == "mouse":
            self.mouse.emit(press.key["value"], False)
        elif press.key and not press.done:
            self._finish(press)
        self._forget(press)
        self.stateChanged.emit()

    @Slot(int)
    def cancel(self, finger):
        """The touch was taken away: nothing is typed."""
        press = self._contacts.get(finger)
        if press:
            press.done = True
            self.up(finger)

    @Slot()
    def reset(self):
        """The page went away: let go of everything."""
        self._release_contacts()
        self._mods = dict.fromkeys(layout.MODIFIERS, 0)
        self._taps.clear()
        self._queue.clear()
        self._lift()
        self.stateChanged.emit()

    def _release_contacts(self):
        for finger in list(self._contacts):
            self.cancel(finger)

    # -- the characters behind a key

    def _wait(self, press, x):
        """Start the time a finger has to rest on this key."""
        press.x = x
        self._held = press
        if press.key and press.key["alternates"] and not press.mods - {"shift"}:
            self._hold.start(LONG_PRESS)
        else:
            self._hold.stop()

    def _open_popup(self):
        self._popup_press, self._popup = self._held, layout.popup(self._held.key)
        self.popupChanged.emit()
        self.felt.emit()

    def _select(self, press, x):
        popup = self._popup
        if abs(x - press.x) < SLOP:
            return              # the finger has not gone anywhere yet
        press.x = -layout.WIDTH     # from now on it is the one nearest to the finger
        selected = max(0, min(len(popup["chars"]) - 1, int((x - popup["x"]) // layout.CELL)))
        if selected != popup["selected"]:
            self._popup = dict(popup, selected=selected)
            self.popupChanged.emit()
            self.felt.emit()

    def _forget(self, press):
        if self._held is press:
            self._held = None
            self._hold.stop()
        if self._popup_press is press:
            self._close_popup()

    def _close_popup(self):
        self._popup_press, self._popup = None, {}
        self.popupChanged.emit()

    def _finish(self, press):
        """The finger is done with its key: type what it stands for, or the character picked from the popup."""
        if press is not self._popup_press:
            self._activate(press)
        else:
            code, shift = layout.US_MAP[self._popup["chars"][self._popup["selected"]]]
            self._send([SHIFT, code] if shift else [code])
            self._use_up(press.mods)
        self._forget(press)

    def _again(self):
        if self._repeating:
            self._type(self._repeating)
            self._repeat.start(REPEAT_INTERVAL)

    def _stop_repeat(self, press):
        if self._repeating is press:
            self._repeating = None
            self._repeat.stop()

    def _activate(self, press):
        action, value = press.key["action"], press.key["value"]
        if action in ("text", "key"):
            self._type(press)
        elif action == "modifier":
            now, state = time.monotonic(), self._mods[value]
            double = now - self._taps.get(value, -1) < DOUBLE_TAP
            self._mods[value] = 2 if state == 1 and double else 1 if state == 0 else 0
            self._taps[value] = now
        elif action == "caps":
            self._mods["shift"] = 0 if self._mods["shift"] == 2 else 2
        elif action == "page":
            self._show(value)
        elif action == "fn":
            if self._page == "fn":
                self._show(self._before_fn)
            else:
                self._before_fn = self._page
                self._show("fn")
        elif action == "pad":
            self.padToggled.emit()

    def _show(self, page):
        # modifiers stay, so that Ctrl on the Fn page works with a letter on the first one
        self._release_contacts()
        self._page = page
        self._rebuild()

    # -- keys

    def _type(self, press):
        key, mods = press.key, set(press.mods)
        if key["action"] == "text":
            char = key["value"]
            if "shift" in mods and (key["letter"] or not press.caps):    # Caps Lock is for letters only
                char = layout.shifted(char)
            code, shift = layout.US_MAP[char]
            shortcut = mods & {"ctrl", "alt", "super", "altgr"}
            if shortcut and key["letter"] and press.caps:
                shift = False        # Caps Lock does not make Ctrl+C a Ctrl+Shift+C
        else:
            code, shift = key["value"], "shift" in mods and not press.caps
            shortcut = mods - {"shift"}
        codes = [layout.MODIFIERS[name] for name in layout.MODIFIERS if name in shortcut]
        self._send(([SHIFT] if shift else []) + codes + [code])
        self._use_up(press.mods)
        if code == ENTER:
            self.entered.emit()

    def _use_up(self, mods):
        for name in mods:
            if self._mods[name] == 1:
                self._mods[name] = 0

    @Slot()
    def open(self):
        """Create the keyboard device; done when the page opens, because the session needs a moment to find it."""
        if self._device:
            return
        codes = {code for code, _ in layout.US_MAP.values()} | set(layout.MODIFIERS.values())
        codes |= {key["value"] for page in layout.PAGES for key in layout.build(page) if key["action"] == "key"}
        try:
            self._device = Virtual("ArmadaLive Keyboard", keys=sorted(codes))
        except OSError as e:
            self._fail(e)
            return
        self._fail(None)
        self._output.start(DISCOVERY)

    def _fail(self, error):
        self._error = f"/dev/uinput: {error.strerror or error}" if error else ""
        self.errorChanged.emit()

    def _send(self, codes):
        self.open()
        if self._device and len(self._queue) < QUEUE:
            self._queue.append(codes)
            if not self._output.isActive():
                self._pump()

    def _emit(self, code, value):
        self._device.emit(EV_KEY, code, value)
        self._device.sync()

    def _lift(self):
        down, self._down = self._down, []
        for code in reversed(down):
            try:
                self._emit(code, 0)
            except OSError:
                pass

    def _pump(self):
        """One key at a time: press it with its modifiers, let go after HOLD, then the next."""
        self._lift()
        if not self._queue or not self._device:
            return
        for code in self._queue.popleft():
            self._down.append(code)
            try:
                self._emit(code, 1)
            except OSError as e:
                self._lift()
                self._queue.clear()
                self._device.close()
                self._device = None       # the next key tries a new one
                self._fail(e)
                return
        self._output.start(HOLD)
