"""Helpers for the first-run setup: opening ES-DE for the user."""
import os, subprocess
from PySide6.QtCore import Property, QObject, Slot

from . import esdelib
from .apps import child_env


class Onboarding(QObject):
    @Property(bool, constant=True)
    def esdeFound(self):
        return os.path.exists(esdelib.APPIMAGE)

    @Slot()
    def openEsde(self):
        """Starts ES-DE here (the bottom screen) so its settings can be changed with touch."""
        if os.path.exists(esdelib.APPIMAGE):
            subprocess.Popen([esdelib.APPIMAGE], env=child_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
