"""Apps started on the bottom screen leave the controller to the game.

InputPlumber's virtual pad is open to the logged-in user, so a Flatpak with `devices=all` (or `input`) can read it too.
Chromium and Electron apps (VacuumTube, YouTube's TV interface; Discord clients; browsers) pass every button to their page
through the Gamepad API, and in the bottom screen's own Plasma session such an app is always the focused window: with a game
on the main screen, the game and the video on the bottom screen both follow the controller.

So a Flatpak that is not a game is started with its devices minus the input ones: `flatpak run --nodevice=all --device=dri
...` (plus any other device it asks for). Touch comes through Wayland and keeps working. Games and emulators
(Categories=Game: RetroArch, Dolphin, Moonlight, ...) keep the controller, and everything else is started by gtk-launch as
before. The permission check needs `flatpak info`, so a Flatpak launch decides on a thread of its own."""
import os, shlex, subprocess, threading

FIELD_CODES = {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}
FORWARDING = {"@@", "@@u", "@@f", "--file-forwarding"}     # files are never passed from the app grid
INPUT = {"all", "input"}


def _split(exec_line):
    try:
        return shlex.split(exec_line or "")
    except ValueError:
        return []


def _run_at(argv):
    """Index of `run` in `... flatpak run ...`, or None."""
    return next((i + 1 for i in range(len(argv) - 1) if os.path.basename(argv[i]) == "flatpak" and argv[i + 1] == "run"), None)


def is_game(categories):
    return "Game" in (categories or "").split(";")


def flatpak_app(exec_line):
    """The app id a desktop entry's Exec runs with `flatpak run` (a wrapper in front is fine), or None."""
    argv = _split(exec_line)
    run = _run_at(argv)
    return next((a for a in argv[run + 1:] if not a.startswith("-")), None) if run is not None else None


def permissions(app_id):
    """The Flatpak's devices (with overrides), or None when flatpak cannot tell."""
    try:
        text = subprocess.run(["flatpak", "info", "--show-permissions", app_id], capture_output=True, text=True,
                              timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Context]" and line.startswith("devices="):
            return {d for d in line[8:].split(";") if d}
    return set() if text else None


def command(exec_line, categories, devices_of=None):
    """The command that starts the entry without input devices, or None when it should start as it always did."""
    app = flatpak_app(exec_line)
    if app is None or is_game(categories):
        return None
    devices = (devices_of or permissions)(app)
    if not devices or not devices & INPUT:
        return None
    argv = [a for a in _split(exec_line) if a not in FIELD_CODES and a not in FORWARDING]
    run = _run_at(argv)
    if "--nodevice=all" in argv[run + 1:]:
        return None                 # the entry already does it
    flags = ["--nodevice=all"] + (["--nodevice=input"] if "input" in devices else [])     # `input` needs Flatpak 1.15.6
    flags += [f"--device={d}" for d in sorted(devices - INPUT | {"dri"})]
    return argv[:run + 1] + flags + argv[run + 1:]


def launch(app_id, entry, env, popen=subprocess.Popen):
    """Starts a catalog app on this screen: gtk-launch, or for a Flatpak that is not a game, its command without input."""
    def start(argv):
        popen(argv, env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    exec_line, categories = entry.get("exec", ""), entry.get("categories", "")
    if flatpak_app(exec_line) is None or is_game(categories):
        start(["gtk-launch", app_id])
        return None
    worker = threading.Thread(target=lambda: start(command(exec_line, categories) or ["gtk-launch", app_id]), daemon=True)
    worker.start()
    return worker
