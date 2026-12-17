"""Lets the Keyboard page stand in for Steam's own on-screen keyboard (steam_keyboard.js does the work, inside Steam).

Steam's keyboard is held back; `asked` tells when Steam wanted to show it and `closed` when it would have taken it away again. The block is a lease that has to be renewed: if the app
stops or hangs, Steam's keyboard is back after a few seconds. Without Steam's debug port (see steamui.py) nothing of this happens."""
import json, os, uuid
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from .steamui import eval_js

RENEW, LEASE = 1500, 5000      # ms
WAIT = 25000                   # ms; the script answers after 20 s at the latest
SETTLE = 350                   # ms before `closed`: going from one text field to the next hides and shows the keyboard, and Enter has to be sent
ASIDE = 15000                  # ms Steam's keyboard is left alone after the page could not take over


class SteamKeyboard(QObject):
    asked = Signal()
    closed = Signal()
    openChanged = Signal()
    swappedChanged = Signal(bool)

    def __init__(self):
        super().__init__()
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "steam_keyboard.js")) as file:
            self._script = file.read().strip()
        self._owner = uuid.uuid4().hex
        self._wanted = self._busy = self._waiting = self._replay = False
        self._sent = False          # what Steam was told last
        self._changes = self._count = 0     # of the script: how often anything happened, and how often Steam asked
        self._open = self._enter = False    # Steam's keyboard would be showing now; Enter would close it
        self._swapped = False       # Steam's "Use Nintendo Button Layout" for the controller
        self._closing = QTimer(self)
        self._closing.setSingleShot(True)
        self._closing.setInterval(SETTLE)
        self._closing.timeout.connect(self.closed)
        self._timer = QTimer(self)
        self._timer.setInterval(RENEW)
        self._timer.timeout.connect(self._sync)
        self._aside = QTimer(self)
        self._aside.setSingleShot(True)
        self._aside.setInterval(ASIDE)
        self._aside.timeout.connect(self._update)

    @Property(bool, notify=openChanged)
    def open(self):
        """Steam waits for a text: a text field is being typed in."""
        return self._open

    @Slot(bool)
    def setBlocked(self, on):
        self._wanted = on
        self._update()

    @Slot()
    def standAside(self):
        """The page could not come up: Steam shows its keyboard after all."""
        if self._on():
            self._replay = True
            self._aside.start()
            self._update()

    def _on(self):
        return self._wanted and not self._aside.isActive()

    def _update(self):
        on = self._on()
        if on == self._timer.isActive():
            return
        self._timer.start() if on else self._timer.stop()
        self._sync()

    def _eval(self, done, timeout, **request):
        eval_js(f"({self._script})({json.dumps(dict(request, owner=self._owner))})", done, timeout=timeout)

    def _sync(self):
        if self._busy:      # one at a time, so that a late renewal cannot overtake the release
            return
        self._busy, self._sent = True, self._on()
        if self._sent:
            self._eval(self._synced, 2000, action="renew", ttlMs=LEASE)
        else:
            replay, self._replay = self._replay, False
            self._eval(self._synced, 2000, action="release", replay=replay)

    def _synced(self, answer):
        self._busy = False
        if self._sent != self._on():
            self._sync()
        elif self._sent and isinstance(answer, dict) and answer.get("active"):
            self._set_swapped(answer)
            self._listen()

    def _set_swapped(self, answer):
        swapped = bool(answer.get("swapped"))
        if swapped != self._swapped:
            self._swapped = swapped
            self.swappedChanged.emit(swapped)

    def _listen(self):
        if not self._waiting:
            self._waiting = True
            self._eval(self._heard, WAIT, action="wait", since=self._changes)

    def _heard(self, answer):
        self._waiting = False
        if not isinstance(answer, dict) or not answer.get("active"):
            self._changes = self._count = 0         # the block is gone (Steam restarted); the next renewal starts over
            self._set_open(False)
            return
        self._set_swapped(answer)
        new, self._count = answer.get("blocked", 0) > self._count, answer.get("blocked", 0)
        self._changes, self._enter = answer.get("changes", 0), bool(answer.get("enter"))
        if self._on():
            self._listen()
            self._set_open(bool(answer.get("open")), new)

    def _set_open(self, on, new=False):
        was, self._open = self._open, on
        if was != on:
            self.openChanged.emit()
        if on and (new or not was):
            self._closing.stop()
            self.asked.emit()
        elif was and not on:
            self._closing.start()

    @Slot()
    def entered(self):
        """Enter was typed on the page. Opened over a game, Steam's keyboard closes with it, but only its own Enter tells Steam."""
        if self._open and self._enter:
            self._set_open(False)
