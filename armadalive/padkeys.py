"""Hands the controller to the Keyboard page while Steam waits for a text, as it would work Steam's own on-screen keyboard.

InputPlumber can send the gamepad's buttons over D-Bus instead of to Steam and the game (its intercept mode). This is only switched on while
the page asks for it, and only when nobody else uses it: if another program takes it over, that one has it until it is switched off again.
A controller that stays away from the game would be bad, so it is given back on every way out: here, when the app quits, and by the service
(ExecStopPost in data/armadalive.service, told by the file MARK) when it crashes."""
import os, subprocess
from PySide6.QtCore import Property, QObject, QProcess, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusConnection

SERVICE, DEVICE = "org.shadowblip.InputPlumber", "/org/shadowblip/InputPlumber/CompositeDevice0"
INTERFACE = "org.shadowblip.Input.CompositeDevice"
OFF, GAMEPAD = 0, 3         # 3: the gamepad only, so volume keys go on working
MARK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "armadalive-pad")
SWAPPED = {"ui_accept": "ui_back", "ui_back": "ui_accept", "ui_action": "ui_context", "ui_context": "ui_action"}     # A and B, X and Y
RETRY = 1000                # ms


def command(*args):
    # where the user may not do this it fails, instead of asking for a password in the middle of a game
    return ["busctl", "--system", "--timeout=2", "--allow-interactive-authorization=no", *args, SERVICE, DEVICE, INTERFACE, "InterceptMode"]


def _mark(on):
    try:
        if on:
            open(MARK, "w").close()
        else:
            os.remove(MARK)
    except OSError:
        pass


class PadKeys(QObject):
    activeChanged = Signal()
    input = Signal(str, bool)       # a button by InputPlumber's name (ui_accept, ui_up, ...), down or up

    def __init__(self):
        super().__init__()
        self._wanted = self._active = self._busy = False
        self._swapped = False
        self._foreign = False       # another program has the controller
        self._process = None
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(RETRY)
        self._retry.timeout.connect(self._sync)
        bus = QDBusConnection.systemBus()       # "1" is what Qt's SLOT() macro prepends
        bus.connect(SERVICE, "", "org.shadowblip.Input.DBusDevice", "InputEvent", self, "1inputEvent(QString,double)")
        bus.connect(SERVICE, DEVICE, "org.freedesktop.DBus.Properties", "PropertiesChanged", self, "1propertiesChanged(QString,QVariantMap,QStringList)")

    @Property(bool, notify=activeChanged)
    def active(self):
        return self._active

    def _set_active(self, on):
        if on != self._active:
            self._active = on
            self.activeChanged.emit()

    @Slot(bool)
    def setWanted(self, on):
        self._wanted = on
        self._sync()

    @Slot(bool)
    def setSwapped(self, on):
        """InputPlumber names the buttons by their place on an Xbox pad; on with Steam's Nintendo button layout."""
        self._swapped = on

    def _sync(self):
        if self._busy or self._wanted == self._active:
            return
        self._busy = True
        if self._wanted:
            self._run(command("get-property"), self._asked)
        else:
            self._run(command("set-property") + ["u", str(OFF)], self._released)

    def _asked(self, ok, answer):
        self._busy = False
        if ok and self._wanted and answer.split() == ["u", str(OFF)]:
            self._busy = True
            _mark(True)
            self._run(command("set-property") + ["u", str(GAMEPAD)], self._taken)

    def _taken(self, ok, _):
        self._busy = False
        if ok and not self._foreign:
            self._set_active(True)
            self._sync()            # not wanted any more by now?
        else:
            _mark(False)

    def _released(self, ok, _):
        self._busy = False
        if ok or not self._active:
            _mark(False)
            self._set_active(False)
            self._sync()
        else:
            self._retry.start()

    def _run(self, args, done):
        process = self._process = QProcess(self)

        def finished(ok):
            if process is self._process:        # a program that cannot start reports only the error, others may report both
                self._process = None
                answer = bytes(process.readAllStandardOutput()).decode(errors="replace")
                process.deleteLater()
                done(ok, answer)
        process.finished.connect(lambda code, status: finished(code == 0 and status == QProcess.ExitStatus.NormalExit))
        process.errorOccurred.connect(lambda error: error == QProcess.ProcessError.FailedToStart and finished(False))
        process.start(args[0], args[1:])

    @Slot(str, "QVariantMap", "QStringList")
    def propertiesChanged(self, _interface, changed, _invalidated):
        mode = changed.get("InterceptMode")
        if mode is None:
            return
        self._foreign = mode not in (OFF, GAMEPAD)
        if self._active and mode != GAMEPAD and not (self._busy and mode == OFF):
            _mark(False)            # someone else's now
            self._set_active(False)
        if mode == OFF:
            self._sync()            # free again

    @Slot(str, float)
    def inputEvent(self, name, value):
        if self._active:
            self.input.emit(SWAPPED.get(name, name) if self._swapped else name, value > 0.5)

    def close(self):
        """The app quits: no time for anything in the background."""
        self._wanted = False
        process, self._process = self._process, None        # its answer does not count any more, but what it does comes before the last word
        if process:
            process.waitForFinished(2500)
        if self._active or os.path.exists(MARK):
            try:
                subprocess.run(command("set-property") + ["u", str(OFF)], timeout=3, check=True, capture_output=True)
            except (OSError, subprocess.SubprocessError):
                return              # the service tries once more
            _mark(False)
            self._active = False
