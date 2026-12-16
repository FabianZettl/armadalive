"""Bringing the bottom screen back when its panel is dark: an AYN press does this before anything else.

On Armada the bottom panel belongs to the bottom screen's own gamescope (a DRM lease from Steam's). That panel can
stay powered down while everything above it keeps running: gamescope was told to let it sleep and never woke it, or
it took the lease again and did not switch the panel on. Then nothing on the bottom screen can be seen or touched, and
the AYN button is the one control left. First gamescope is asked to wake the panel; if it stays dark, the bottom
screen is restarted (its gamescope and Plasma session) and woken again. The restart runs as a unit of its own,
because it ends this app as well, which its own unit then starts again."""
import os, subprocess, threading
from PySide6.QtCore import QObject, QTimer, Slot
from .panel import Panel

SOCKET = "gamescope-secondary"                  # the bottom gamescope's Wayland socket (linked by Armada at its start)
SLEEPING = "/run/armada/fake-suspend.active"    # Armada's sleep: every screen is meant to be dark then
CHECK = 1500                                    # ms between the wake and the decision to restart
UNIT = "armadalive-bottom-restart"
# Restarts the bottom screen and wakes the new panel once its gamescope answers. $1: the panel's connector.
RESTART = r'''c="$1"
lit() { for f in /sys/class/drm/card*-"$c"/dpms; do [ "$(cat "$f" 2>/dev/null)" = On ] && return 0; done; return 1; }
systemctl --user restart armada-bottom-gamescope.service
systemctl --user start armada-bottom-screen.service
i=0
while [ "$i" -lt 30 ]; do
    sleep 1; i=$((i + 1))
    lit && exit 0
    GAMESCOPE_WAYLAND_DISPLAY=gamescope-secondary timeout 5 gamescopectl drm_sleep_internal_screen 0 >/dev/null 2>&1
done
echo "ArmadaLive: the bottom panel stayed dark after a restart" >&2
exit 1'''


def wake_command():
    return ["gamescopectl", "drm_sleep_internal_screen", "0"]


class BottomScreen(QObject):
    def __init__(self, panel=None, runtime=None, sleeping=SLEEPING):
        super().__init__()
        self._panel = panel or Panel()
        self._runtime = runtime or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self._sleeping = sleeping
        self._check = QTimer(self)
        self._check.setSingleShot(True)
        self._check.setInterval(CHECK)
        self._check.timeout.connect(self._after_wake)

    def _here(self):
        """Armada's Game mode with a bottom gamescope, awake: the only place this applies."""
        return (bool(self._panel.connector) and os.path.exists(os.path.join(self._runtime, SOCKET))
                and not os.path.exists(self._sleeping))

    @Slot(result=bool)
    def recover(self):
        """For an AYN press. If the bottom panel is dark, start bringing it back and return True: the press is used up."""
        self._panel.refresh()
        if self._panel.on or not self._here():
            return False
        if not self._check.isActive():
            threading.Thread(target=self._run, args=(wake_command(),), daemon=True).start()
            self._check.start()
        return True

    def _after_wake(self):
        self._panel.refresh()
        if not self._panel.on and self._here():
            self._run(["systemd-run", "--user", "--collect", "--quiet", f"--unit={UNIT}", "--property=Type=exec",
                       "sh", "-c", RESTART, "sh", self._panel.connector])

    def _run(self, argv):
        env = dict(os.environ, GAMESCOPE_WAYLAND_DISPLAY=SOCKET, XDG_RUNTIME_DIR=self._runtime)
        try:
            subprocess.run(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        except (OSError, subprocess.SubprocessError):
            pass                    # a restart already under way keeps its unit name: nothing more to do
