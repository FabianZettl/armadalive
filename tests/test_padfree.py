import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from armadalive import apps, padfree

VACUUMTUBE = "/usr/bin/flatpak run --branch=stable --arch=aarch64 --command=vacuumtube --file-forwarding rocks.shy.VacuumTube @@u %U @@"
ALL = lambda app: {"all"}


class Command(unittest.TestCase):
    def test_a_video_app_with_every_device_keeps_only_the_gpu(self):
        self.assertEqual(padfree.command(VACUUMTUBE, "AudioVideo;Video;", ALL),
                         ["/usr/bin/flatpak", "run", "--nodevice=all", "--device=dri", "--branch=stable", "--arch=aarch64",
                          "--command=vacuumtube", "rocks.shy.VacuumTube"])

    def test_other_devices_stay_and_input_goes(self):
        argv = padfree.command("flatpak run dev.vencord.Vesktop %U", "Network;", lambda app: {"dri", "input", "kvm"})
        self.assertEqual(argv, ["flatpak", "run", "--nodevice=all", "--nodevice=input", "--device=dri", "--device=kvm",
                                "dev.vencord.Vesktop"])

    def test_a_wrapper_in_front_of_flatpak_run(self):
        line = "/home/u/.local/bin/open-here youtube VacuumTube -- /usr/bin/flatpak run rocks.shy.VacuumTube"
        asked = []
        argv = padfree.command(line, "AudioVideo;", lambda app: asked.append(app) or {"all"})
        self.assertEqual(asked, ["rocks.shy.VacuumTube"])
        self.assertEqual(argv[-4:], ["run", "--nodevice=all", "--device=dri", "rocks.shy.VacuumTube"])

    def test_left_as_they_are(self):
        self.assertIsNone(padfree.command("flatpak run org.libretro.RetroArch", "Game;Emulator;", ALL))     # games keep it
        self.assertIsNone(padfree.command("firefox %u", "Network;", ALL))                                   # not a Flatpak
        self.assertIsNone(padfree.command("flatpak run org.kde.okular", "Office;", lambda app: {"dri"}))    # no input
        self.assertIsNone(padfree.command("flatpak run org.kde.okular", "Office;", lambda app: None))       # flatpak failed
        self.assertIsNone(padfree.command('flatpak run "unclosed', "Office;", ALL))
        self.assertIsNone(padfree.command("flatpak run --nodevice=all --device=dri rocks.shy.VacuumTube", "AudioVideo;", ALL))

    def test_reads_the_devices_flatpak_reports(self):
        info = "[Context]\nshared=ipc;network;\ndevices=all;\n\n[Session Bus Policy]\norg.x=talk\n"
        with mock.patch.object(padfree.subprocess, "run", return_value=mock.Mock(stdout=info)):
            self.assertEqual(padfree.permissions("rocks.shy.VacuumTube"), {"all"})
        with mock.patch.object(padfree.subprocess, "run", side_effect=OSError):
            self.assertIsNone(padfree.permissions("x"))


class Launch(unittest.TestCase):
    def test_plain_entries_still_go_through_gtk_launch_at_once(self):
        popen = mock.Mock()
        self.assertIsNone(padfree.launch("firefox", {"exec": "firefox %u", "categories": "Network;"}, {"A": "1"}, popen))
        popen.assert_called_once_with(["gtk-launch", "firefox"], env={"A": "1"}, start_new_session=True,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_a_flatpak_video_app_starts_without_input(self):
        popen = mock.Mock()
        with mock.patch.object(padfree, "permissions", ALL):
            padfree.launch("rocks.shy.VacuumTube", {"exec": VACUUMTUBE, "categories": "AudioVideo;"}, {}, popen).join(3)
        self.assertEqual(popen.call_args.args[0][:4], ["/usr/bin/flatpak", "run", "--nodevice=all", "--device=dri"])

    def test_the_app_grid_uses_it(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "rocks.shy.VacuumTube.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName=VacuumTube\nExec={VACUUMTUBE}\nCategories=AudioVideo;Video;\n")
            with mock.patch.object(apps, "APP_DIRS", [tmp]):
                entry = apps._catalog()["rocks.shy.VacuumTube"]
        self.assertEqual((entry["exec"], entry["categories"]), (VACUUMTUBE, "AudioVideo;Video;"))


if __name__ == "__main__":
    unittest.main()
