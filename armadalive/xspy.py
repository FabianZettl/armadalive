"""X root properties as they change, from one long-running `xprop -spy` instead of an `xprop` started every second.

xprop prints the properties once, then again each time one of them changes, and sleeps in between: with a game running and
nothing changing it costs nothing. It ends when the X server goes away (gamescope restarts) or does not know one of the
names; until it runs again the owner's own polling takes over (`running` tells it when)."""
import os, re, shutil
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

LINE = re.compile(r"^(\w+)(?:\(\w+\) = (.*)|:\s+not found\.)$")
RETRY = 5000    # ms before a spy that ended is started again


def parse(line):
    """(name, first number or None) for a line of xprop, or None for anything else."""
    match = LINE.match(line.strip())
    if not match:
        return None
    value = (match[2] or "").split(",")[0].strip()
    return match[1], int(value) if value.isdecimal() else None


class RootSpy(QObject):
    changed = Signal(object)    # {name: number} of the names that are set, after every change
    runningChanged = Signal(bool)

    def __init__(self, parent, names, env=None, retry=RETRY, program="xprop"):
        super().__init__(parent)
        self._names, self._env, self._program = tuple(names), env, program
        self._values, self._process, self._running, self._seen = {}, None, False, set()
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(retry)
        self._retry.timeout.connect(self.start)
        self.destroyed.connect(self._retry.stop)
        self.start()

    @property
    def running(self):
        """True once xprop has reported every name: from then on its changes are all there is to know."""
        return self._running

    def start(self):
        if self._process is not None or not shutil.which(self._program):
            return      # no xprop at all: the owner keeps polling, and nothing is started again and again
        process = self._process = QProcess(self)
        self._seen = set()
        environment = QProcessEnvironment()
        for key, value in (self._env or os.environ).items():
            environment.insert(key, value)
        process.setProcessEnvironment(environment)
        process.setStandardErrorFile(QProcess.nullDevice())
        process.readyReadStandardOutput.connect(lambda: self._read(process))
        process.finished.connect(lambda *_: self._ended(process))
        process.errorOccurred.connect(lambda error: error == QProcess.ProcessError.FailedToStart and self._ended(process))
        process.start(self._program, ["-root", "-spy", *self._names])

    def stop(self):
        self._retry.stop()
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.waitForFinished(1000)
            process.deleteLater()
        self._set_running(False)

    def _read(self, process):
        if process is not self._process:
            return
        values = dict(self._values)
        while process.canReadLine():
            found = parse(bytes(process.readLine()).decode(errors="replace"))
            if found and found[0] in self._names:
                name, value = found
                self._seen.add(name)
                if value is None:
                    values.pop(name, None)
                else:
                    values[name] = value
        began = not self._running and self._seen >= set(self._names)
        moved, self._values = values != self._values, values
        if began:
            self._set_running(True)
        if began or moved and self._running:
            self.changed.emit(dict(values))

    def _ended(self, process):
        if process is not self._process:
            return
        self._process = None
        process.deleteLater()
        self._values = {}
        self._set_running(False)
        self._retry.start()

    def _set_running(self, on):
        if on != self._running:
            self._running = on
            self.runningChanged.emit(on)
