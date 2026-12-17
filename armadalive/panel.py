"""Whether the bottom screen's panel is lit, as the kernel sees it.

This is not ArmadaLive's own "screen off" (a black page): the panel itself can be powered down, for instance
when the compositor of the bottom screen lost it. Then nothing ArmadaLive shows can be seen, so it must not stand
in for anything on the top screen. The connector comes from Armada's device settings; where it cannot be told
(another system, desktop mode), the panel counts as lit and nothing changes."""
import glob, os, shlex, subprocess
from PySide6.QtCore import Property, QObject, QTimer, Signal

DRM = "/sys/class/drm"
DEVICE_ENV = "/usr/libexec/armada/device-env"
POLL = 1000            # ms


def connector():
    """The bottom screen's connector name (e.g. DSI-1), or "" if this is not known."""
    name = os.environ.get("ARMADA_SECONDARY_CONNECTOR")
    if name is None and os.access(DEVICE_ENV, os.X_OK):
        try:
            out = subprocess.run([DEVICE_ENV], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for line in out.splitlines():
            if line.startswith("ARMADA_SECONDARY_CONNECTOR="):
                value = shlex.split(line.split("=", 1)[1])
                name = value[0] if value else ""
    return name or ""


def lit(name, root=DRM):
    """True or False as the kernel reports it; None if there is no such connector to ask."""
    if not name or "/" in name:
        return None
    for path in sorted(glob.glob(os.path.join(root, f"card*-{glob.escape(name)}", "dpms"))):
        try:
            with open(path) as file:
                return file.read().strip() == "On"
        except OSError:
            continue
    return None


class Panel(QObject):
    changed = Signal()

    def __init__(self, name=None, root=DRM):
        super().__init__()
        self._name = connector() if name is None else name
        self._root = root
        self._on = self._read()
        self._timer = QTimer(self)
        self._timer.setInterval(POLL)
        self._timer.timeout.connect(self.refresh)
        if lit(self._name, root) is not None:      # nothing to watch where the state cannot be read
            self._timer.start()

    def _read(self):
        state = lit(self._name, self._root)
        return True if state is None else state

    def refresh(self):
        on = self._read()
        if on != self._on:
            self._on = on
            self.changed.emit()

    @Property(bool, notify=changed)
    def on(self):
        """The bottom panel is lit (or its state cannot be read)."""
        return self._on

    @Property(str, constant=True)
    def connector(self):
        return self._name
