"""Coming up over an app that covers the whole bottom Plasma session, such as the second screen of an Android game.

On Armada the bottom screen is a gamescope of its own with Plasma as one window in it. A dual-screen app run by Lepton
connects to that gamescope directly and lands above Plasma, so raising our window in KWin changes nothing that can be seen.
Outside Steam mode gamescope has no way to pick another window, but it does have the role Steam's own overlay uses: a window
marked STEAM_OVERLAY is drawn on top, and with STEAM_INPUT_FOCUS it gets the touches too. Plasma's window is given that role
while ArmadaLive is wanted over the app, and loses it again to show the app, which keeps running underneath.

The root property LIFTED remembers which window has the role: Plasma's is missing from gamescope's list meanwhile, and
the role must survive a restart of this app. Anywhere else (no bottom gamescope, desktop mode) nothing is ever covered."""
import os, re, subprocess
from functools import partial
from PySide6.QtCore import Property, QObject, Signal, Slot
from .commands import Commands, run
from .poller import Poller

SOCKET = "gamescope-secondary"          # the bottom gamescope's Wayland socket (linked by Armada at its start)
ENV_FILE = "armada-bottom-env"          # written next to it: the X display of that gamescope
FOCUSED, WINDOWS, LIFTED = "GAMESCOPE_FOCUSED_WINDOW", "GAMESCOPE_FOCUSABLE_WINDOWS", "ARMADALIVE_LIFTED"
ROLE = ("STEAM_INPUT_FOCUS", "STEAM_OVERLAY")
POLL = 1000            # ms


def bottom_display(runtime):
    """The bottom gamescope's X display (e.g. :2, another one each boot), or "" where there is none."""
    if not os.path.exists(os.path.join(runtime, SOCKET)):
        return ""
    try:
        with open(os.path.join(runtime, ENV_FILE)) as file:
            for line in file:
                if line.startswith("DISPLAY="):
                    return line.partition("=")[2].strip().strip("\"'")
    except OSError:
        pass
    return ""


def is_kwin(pid):
    try:
        with open(f"/proc/{pid}/comm") as file:
            return file.read().strip().startswith("kwin_wayland")
    except OSError:
        return False


def parse(text, kwin=is_kwin):
    """(Plasma's window or 0, whether an app is there besides it, whether that app is in front, whether Plasma is lifted)"""
    props = {}
    for line in text.splitlines():
        match = re.match(r"(\w+)\(CARDINAL\) = ([\d, ]+)$", line.strip())
        if match:
            props[match[1]] = [int(n) for n in match[2].split(",")]
    focused, lifted = (props.get(name, [0])[0] for name in (FOCUSED, LIFTED))
    flat = props.get(WINDOWS, [])
    plasma, apps = lifted, set()
    for window, _, pid in zip(*[iter(flat)] * 3):       # gamescope lists window, app id, process
        if window == lifted or kwin(pid):
            plasma = window
        else:
            apps.add(window)
    return plasma, bool(apps), focused in apps, bool(lifted)


def _set_role(display, window, on):
    env = dict(os.environ, DISPLAY=display)
    if on:          # remembered first: a role nobody knows about could not be taken away again
        run("xprop", "-root", "-f", LIFTED, "32c", "-set", LIFTED, str(window), env=env)
        for name in ROLE:
            run("xprop", "-id", str(window), "-f", name, "32c", "-set", name, "1", env=env)
    else:
        for name in reversed(ROLE):
            run("xprop", "-id", str(window), "-remove", name, env=env)
        run("xprop", "-root", "-remove", LIFTED, env=env)


class OuterLayer(QObject):
    changed = Signal()

    def __init__(self, runtime=None, poll=POLL):
        super().__init__()
        self._runtime = runtime or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self._display, self._plasma = "", 0
        self._app = self._in_front = self._lifted = False
        self._shown = (False, False, False)
        self._commands = Commands(self, ("role",))
        self._commands.completed.connect(self._settled)
        self._poller = Poller(self, self._read, self._apply, poll)

    def _read(self):
        display = bottom_display(self._runtime)
        if not display:
            return "", 0, False, False, False
        try:
            reply = subprocess.run(["xprop", "-root", FOCUSED, WINDOWS, LIFTED], env=dict(os.environ, DISPLAY=display),
                                   capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return None if reply.returncode else (display, *parse(reply.stdout))

    def _apply(self, state):
        if self._commands.pending("role"):
            return                      # read before the change under way
        self._commands.observed("role")
        self._display, self._plasma, self._app, self._in_front, self._lifted = state
        if self._lifted and not self._app:
            self.drop()                 # the app was closed: Plasma is an ordinary window again
        self._publish()

    def _publish(self):
        shown = self.covered, self.lifted, self._app
        if shown != self._shown:
            self._shown = shown
            self.changed.emit()

    @Slot(str, object, object)
    def _settled(self, *_):
        self._poller.refresh()
        self._publish()

    @Property(bool, notify=changed)
    def lifted(self):
        """Plasma, and ArmadaLive in it, is shown over an app (or is about to be)."""
        return bool(self._commands.target("role", self._lifted))

    @Property(bool, notify=changed)
    def app(self):
        """An app has a window of its own next to Plasma, in front or not."""
        return self._app

    @Property(bool, notify=changed)
    def covered(self):
        """An app hides the whole Plasma session, whatever KWin says about our window."""
        return self._app and (self._in_front or self._lifted) and not self.lifted

    def _change(self, on):
        if self._display and self._plasma and on != self.lifted:
            self._commands.submit("role", partial(_set_role, self._display, self._plasma, on), on)
            self._publish()

    @Slot()
    def lift(self):
        """Show Plasma over the app that covers it. Does nothing when there is none."""
        if self.covered:
            self._change(True)

    @Slot()
    def drop(self):
        """Back to the app."""
        self._change(False)
