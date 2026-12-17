"""The Keyboard page: a virtual US keyboard for the session on the top screen, typed on by several fingers at once.

How touches become keys (the key under the finger counts when it lifts or the next key goes down, modifiers for one key or locked with a
double tap, repeating Backspace and arrows, more characters behind a held key) is adapted from Thor Ergo by seekingalphacrawler (MIT, see CREDITS.md). Nothing typed is
logged or saved.

A finger that slides on over the letters swipes a word instead (swipe.py). While Steam waits for a text, the controller works the keys too (padkeys.py)."""
from collections import deque
import threading, time
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from . import keyboard_layout as layout, swipe
from .trackpad import EV_KEY, Virtual

REPEAT_DELAY, REPEAT_INTERVAL = 350, 60    # ms
LONG_PRESS = 300                           # ms until a held key offers the characters behind it; the same as Android's keyboard and Gboard
SLOP = 22                                  # layout units a finger may stray over the edge of its key before the next one counts
DOUBLE_TAP = 0.35                          # s: a second tap on a modifier within this locks it
HOLD = 20                                  # ms a key stays down, so that programs that poll see it
DISCOVERY = 700                            # ms until the session has noticed the new device; keys typed before wait for it
QUEUE = 96
SWIPE = 1.6                                # keys a finger has to slide for a swipe; less is a slip that corrects the key
TRAIL = 24                                 # points of a swipe that are drawn
FIXABLE = 8000                             # ms a swiped word can be swapped for another or taken back whole; later the text cursor may be elsewhere
STEP_DELAY, STEP_INTERVAL = 350, 90        # ms: the controller's cursor while a direction is held
SHIFT, BACKSPACE, ENTER = layout.MODIFIERS["shift"], 14, 28


class Press:
    def __init__(self, key, mods, caps):
        self.key, self.mods, self.caps = key, mods, caps      # key: the one under the finger now, None beside the keys
        self.x = 0.0
        self.done = False       # typed already, or not to be typed
        self.path = None        # where the finger has been, as long as this can be a swipe
        self.slid = 0.0         # how far that is, in keys
        self.swiping = False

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
    trailChanged = Signal()
    wordsChanged = Signal()
    cursorChanged = Signal()
    dismissed = Signal()           # B (or the Steam button) on the controller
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
        self._swipe, self._decoder, self._loading, self._trail = True, None, None, []
        self._last = ""         # the character before the text cursor, as far as it is known
        self._word, self._others, self._word_keys = None, [], []       # the word just swiped (text, character before it, with a space?), what else it may be
        self._swiped = False    # a swiped word was the last thing typed
        self._fixable = self._timer(self._settle)
        self._cursor, self._column = None, 0.0      # the key the controller is on
        self._stepping, self._direction = self._timer(self._step_again), ""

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
        return [p.key["id"] for p in self._contacts.values() if p.key and not p.swiping]

    @Property("QVariantMap", notify=popupChanged)
    def popup(self):
        """The characters behind the held key: x, y, w, h, chars and which one is selected; empty without one."""
        return self._popup

    @Property(str, notify=errorChanged)
    def error(self):
        return self._error

    @Property("QVariantList", notify=trailChanged)
    def trail(self):
        """The last bit of a swipe: x, y, x, y, ..."""
        return self._trail

    @Property("QVariantList", notify=wordsChanged)
    def words(self):
        """Keys with the other words the last swipe may have meant."""
        return self._word_keys

    @Property(str, notify=cursorChanged)
    def cursor(self):
        return self._cursor["id"] if self._cursor else ""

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

    @Slot(bool)
    def setSwipe(self, on):
        """Whether sliding over the letters types a word."""
        self._swipe = on
        if on and not self._decoder and not self._loading:       # takes a quarter of a second, so not in the way of the first swipe
            self._loading = threading.Thread(target=self._load, daemon=True)
            self._loading.start()

    def _load(self):
        across, down = layout.PITCH
        self._decoder = swipe.Decoder({key["value"]: ((key["x"] + key["w"] / 2) / across, (key["y"] + key["h"] / 2) / down)
                                       for key in layout.build() if key["letter"]})

    def _rebuild(self):
        self._keys = layout.build(self._page, self._pad)
        self._word_keys = layout.words(self._keys, self._others)
        self.keysChanged.emit()
        self.wordsChanged.emit()
        self.stateChanged.emit()
        self._place_cursor()

    def _hit(self, x, y):
        key = layout.hit(self._word_keys, x, y) or layout.hit(self._keys, x, y)
        # while the controller works the keys, the page says there what its buttons do, instead of the mouse buttons
        return None if key and key["action"] == "mouse" and self._cursor else key

    # -- touches, in layout coordinates

    @Slot(int, float, float, result=bool)
    def down(self, finger, x, y):
        """A finger went down; true when there is a key under it."""
        key = self._hit(x, y)
        if key is None or finger in self._contacts:
            return False
        press = self._press(finger, key, x)
        if self._swipe and self._page == "abc" and key["letter"] and not press.mods - {"shift"}:
            press.path = [(x, y)]
        return True

    def _press(self, finger, key, x):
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
            self.textCursorMoved()
            self.mouse.emit(key["value"], True)
        elif key["action"] == "key" and key["value"] in layout.REPEATS:
            press.done = True
            self._type(press)
            self._repeating = press
            self._repeat.start(REPEAT_DELAY)
        else:
            self._wait(press, x)
        self.stateChanged.emit()
        return press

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
            press.key = press.path = None
        if press.path and not press.done and self._slide(press, x, y):
            return
        if press.key and layout.near(press.key, x, y, SLOP):
            return
        if press.done:      # typed when it went down (a repeating key, or overtaken by the next one): sliding off only ends that
            if press is self._repeating:
                self._stop_repeat(press)
                press.key = None
                self.stateChanged.emit()
            return
        key = self._hit(x, y)      # the key the finger lifts from is the one that counts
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
        self._end_trail(press)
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
        self.textCursorMoved()
        self.stateChanged.emit()

    def _release_contacts(self):
        for finger in list(self._contacts):
            self.cancel(finger)

    # -- swiping a word

    def _slide(self, press, x, y):
        """The finger moved on: true when this is a swipe by now."""
        (across, down), (px, py) = layout.PITCH, press.path[-1]
        press.slid += (((x - px) / across) ** 2 + ((y - py) / down) ** 2) ** 0.5
        press.path.append((x, y))
        if not press.swiping:
            if press.slid < SWIPE:
                return False
            press.swiping = True
            self._hold.stop()
            self.stateChanged.emit()
        self._trail = [value for point in press.path[-TRAIL:] for value in point]
        self.trailChanged.emit()
        return True

    def _end_trail(self, press):
        if press.swiping and self._trail:
            self._trail = []
            self.trailChanged.emit()

    def _type_swipe(self, press):
        if not self._decoder:
            self.setSwipe(True)
            self._loading.join()
        across, down = layout.PITCH
        found = self._decoder.words([(x / across, y / down) for x, y in press.path])
        if press.caps:
            found = [word.upper() for word in found]
        elif "shift" in press.mods:
            found = [word[0].upper() + word[1:] for word in found]
        found = list(dict.fromkeys(found))
        self._use_up(press.mods)
        if not found:
            return
        space = self._last.isalnum() or self._last in tuple(".,!?;:)")
        if self._send(*self._strokes(" " * space + found[0])):
            self._word, self._last, self._swiped = (found[0], self._last, space), found[0][-1], True
            self._offer(found[1:])

    @staticmethod
    def _strokes(text):
        return [[SHIFT, code] if shift else [code] for code, shift in (layout.US_MAP[char] for char in text)]

    def _offer(self, words):
        self._others = words
        self._word_keys = layout.words(self._keys, words)
        self._fixable.start(FIXABLE) if self._word else self._fixable.stop()
        self.wordsChanged.emit()
        self._place_cursor()

    def _settle(self):
        """The swiped word stays as it is."""
        if self._word:
            self._word = None
            self._offer([])

    def _swap(self, word):
        """Another word was meant."""
        if self._word and word in self._others:
            old, before, space = self._word
            if self._send(*[[BACKSPACE]] * len(old), *self._strokes(word)):
                self._word, self._last = (word, before, space), word[-1]
                self._offer([old if other == word else other for other in self._others])

    @Slot()
    def textCursorMoved(self):
        """Something else may have happened to the text: a click, for example."""
        self._last, self._swiped = "", False
        self._settle()

    # -- the controller

    @Slot(bool)
    def setPadKeys(self, on):
        """Whether the controller works the keys; then one of them has a frame."""
        if on == bool(self._cursor):
            return
        self._stepping.stop()
        for finger in [finger for finger in self._contacts if isinstance(finger, str)]:
            self.cancel(finger)
        self._cursor = next((key for key in self._keys if key["id"] == "char:g"), self._reachable()[0]) if on else None
        if on:
            self._column = self._cursor["x"] + self._cursor["w"] / 2
        self.cursorChanged.emit()

    def _reachable(self):
        return self._word_keys + [key for key in self._keys if key["action"] != "mouse"]

    def _place_cursor(self):
        """The keys have changed: stay on the same one, or where it was."""
        if not self._cursor:
            return
        old, keys = self._cursor, self._reachable()
        x, y = old["x"] + old["w"] / 2, old["y"] + old["h"] / 2
        self._cursor = (next((key for key in keys if key["id"] == old["id"]), None)
                        or min(keys, key=lambda key: abs(key["x"] + key["w"] / 2 - x) + 2 * abs(key["y"] + key["h"] / 2 - y)))
        self.cursorChanged.emit()

    @Slot(str, bool)
    def padKey(self, name, down):
        """A button of the controller, by InputPlumber's name. It types like a finger would, with everything a held key does."""
        if not self._cursor:
            return
        direction = name[3:] if name in ("ui_left", "ui_right", "ui_up", "ui_down") else ""
        if direction:
            if down:
                self._direction = direction
                self._step()
                self._stepping.start(STEP_DELAY)
            elif direction == self._direction:
                self._stepping.stop()
        elif name in ("ui_back", "ui_guide"):
            if down:
                self.dismissed.emit()
        elif not down:
            self.up(name)
        elif name not in self._contacts:
            key = self._cursor if name == "ui_accept" else layout.button(name)
            if key:
                self._press(name, key, key.get("x", 0) + key.get("w", 0) / 2)

    def _step_again(self):
        self._step()
        self._stepping.start(STEP_INTERVAL)

    def _step(self):
        held = self._contacts.get("ui_accept")
        if held and held is self._popup_press:
            if self._direction in ("left", "right"):
                self._pick(self._popup["selected"] + (1 if self._direction == "right" else -1))
            return
        self.up("ui_accept")        # on to the next key before the button is quite up
        key = layout.step(self._reachable(), self._cursor, self._direction, self._column)
        if key["id"] != self._cursor["id"]:
            self._cursor = key
            if self._direction in ("left", "right"):
                self._column = key["x"] + key["w"] / 2
            self.cursorChanged.emit()
            self.felt.emit()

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
        self._pick(int((x - popup["x"]) // layout.CELL))

    def _pick(self, selected):
        selected = max(0, min(len(self._popup["chars"]) - 1, selected))
        if selected != self._popup["selected"]:
            self._popup = dict(self._popup, selected=selected)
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
        if press.swiping:
            self._type_swipe(press)
        elif press is not self._popup_press:
            self._activate(press)
        else:
            char = self._popup["chars"][self._popup["selected"]]
            self._send(*self._strokes(self._spaced(char)))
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
        elif action == "word":
            self._swap(value)

    def _show(self, page):
        # modifiers stay, so that Ctrl on the Fn page works with a letter on the first one
        self._release_contacts()
        self._page = page
        self._rebuild()

    # -- keys

    def _type(self, press):
        key, mods, space = press.key, set(press.mods), []
        if key["action"] == "text":
            char = key["value"]
            if "shift" in mods and (key["letter"] or not press.caps):    # Caps Lock is for letters only
                char = layout.shifted(char)
            code, shift = layout.US_MAP[char]
            shortcut = mods & {"ctrl", "alt", "super", "altgr"}
            if shortcut and key["letter"] and press.caps:
                shift = False        # Caps Lock does not make Ctrl+C a Ctrl+Shift+C
            if shortcut:
                self.textCursorMoved()
            else:
                space = self._strokes(self._spaced(char)[:-1])
        else:
            code, shift = key["value"], "shift" in mods and not press.caps
            shortcut = mods - {"shift"}
            if code == BACKSPACE and self._word and not mods:
                word, before, spaced = self._word        # a swiped word goes as it came: in one go
                self._send(*[[BACKSPACE]] * (len(word) + spaced))
                self.textCursorMoved()
                self._last = before
                return
            self.textCursorMoved()
        codes = [layout.MODIFIERS[name] for name in layout.MODIFIERS if name in shortcut]
        self._send(*space, ([SHIFT] if shift else []) + codes + [code])
        self._use_up(press.mods)
        if code == ENTER:
            self.entered.emit()

    def _spaced(self, char):
        """A character that is typed on its own, after a space if it begins a new word behind a swiped one."""
        space = " " if self._swiped and char.isalnum() else ""
        self._settle()
        self._last, self._swiped = char, False
        return space + char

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

    def _send(self, *strokes):
        """Type these, all or none; every one is a list of keys held together."""
        self.open()
        if not self._device or len(self._queue) + len(strokes) > QUEUE:
            return False
        self._queue.extend(strokes)
        if not self._output.isActive():
            self._pump()
        return True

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
