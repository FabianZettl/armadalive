"""Trading the two screens: Steam with its game goes to the bottom one, Plasma with its apps (and this app) to the top one.

Needs a gamescope that can do it: both compositors keep running and only trade panels, so no app or game is closed or
restarted. Such a gamescope says so in the root property STATE on Steam's X display: supported, swapped, a serial that
moves when a request is finished, and its result. Without that property there is nothing to offer.

Only meant for separate things on the two screens. An app that uses both, where one screen belongs to the other, stays as it is:
gamescope itself refuses while such an app leases the bottom panel (melonDS, Azahar), and the ones that are a window next
to Plasma instead (Android games run by Lepton) are kept out here. If one starts while the screens are swapped, they go
back first."""
import os, re, subprocess, time
from PySide6.QtCore import Property, QObject, Signal, Slot
from .commands import Commands, run
from .gamescope import ENV
from .poller import Poller

STATE = "GAMESCOPE_SCREEN_SWAP"
SOCKET = "gamescope-primary"    # Steam's gamescope (linked by Armada at its start)
POLL = 1000                     # ms
PATIENCE = 4.0                  # s until a request must be finished
# gamescope's result -> the notice shown for it
RESULTS = {3: "dual", 4: "external", 8: "reverted"}


def parse(text):
    """(supported, swapped, serial, result)"""
    match = re.search(STATE + r"\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)", text)
    if not match:
        return False, False, 0, 0
    supported, swapped, serial, result = (int(n) for n in match.groups())
    return bool(supported), bool(swapped), serial, result


def read():
    reply = subprocess.run(["xprop", "-root", STATE], env=ENV, capture_output=True, text=True, timeout=3)
    if reply.returncode:
        raise OSError("xprop failed")
    return parse(reply.stdout)


def request(swapped):
    """Trade the screens, or trade them back, and wait for the outcome. Raises with the notice code when it did not work."""
    _, now, serial, _ = read()
    if now == swapped:
        return
    run("gamescopectl", "drm_lease_swap", str(int(swapped)), env=dict(os.environ, GAMESCOPE_WAYLAND_DISPLAY=SOCKET))
    deadline = time.monotonic() + PATIENCE
    while time.monotonic() < deadline:
        time.sleep(0.1)
        _, now, latest, result = read()
        if latest != serial:
            if now != swapped:
                raise RuntimeError(RESULTS.get(result, "failed"))
            return
    raise RuntimeError("failed")


class ScreenSwap(QObject):
    changed = Signal()
    notice = Signal(str)        # dual, external, reverted, failed: not swapped; restored: put back for a dual-screen app

    def __init__(self, outer, poll=POLL):
        super().__init__()
        self._outer = outer
        self._available = self._swapped = False
        self._serial = None
        self._shown = (False, False)
        self._commands = Commands(self, ("swap",))
        self._commands.completed.connect(self._settled)
        self._poller = Poller(self, read, self._apply, poll)
        outer.changed.connect(self._keep_dual_screen_apps)

    def _apply(self, state):
        if self._commands.pending("swap"):
            return                      # read before the change under way
        self._commands.observed("swap")
        self._available, self._swapped, serial, result = state
        if self._serial is not None and serial != self._serial and result == 8:
            self.notice.emit("reverted")        # gamescope could not keep the new layout and undid it by itself
        self._serial = serial
        self._keep_dual_screen_apps()
        self._publish()

    def _keep_dual_screen_apps(self):
        if self.swapped and self._outer.app and not self._commands.pending("swap"):
            self._submit(False)
            self.notice.emit("restored")

    def _publish(self):
        shown = self._available, self.swapped
        if shown != self._shown:
            self._shown = shown
            self.changed.emit()

    def _submit(self, swapped):
        self._commands.submit("swap", lambda: request(swapped), swapped)
        self._publish()

    @Slot(str, object, object)
    def _settled(self, _channel, _request, result):
        if not result.succeeded:
            self.notice.emit(result.error if result.error in ("dual", "external", "reverted") else "failed")
        self._serial = None             # this request's own outcome has been dealt with
        self._poller.refresh()
        self._publish()

    @Property(bool, notify=changed)
    def available(self):
        return self._available

    @Property(bool, notify=changed)
    def swapped(self):
        """Steam is on the bottom screen and this app on the top one (or about to be)."""
        return bool(self._commands.target("swap", self._swapped))

    @Slot()
    def toggle(self):
        if not self._available or self._commands.pending("swap"):
            return
        if not self.swapped and self._outer.app:
            self.notice.emit("dual")
        else:
            self._submit(not self.swapped)
