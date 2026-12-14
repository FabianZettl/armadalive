import os, shutil, subprocess, tempfile, unittest
from unittest import mock

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "ayn-button.sh")


def entry(name, code, target):
    return (f"  - name: {name}\n    source_events:\n      - evdev:\n          event_type: KEY\n          event_code: {code}\n"
            f"          value_type: button\n    target_event:\n      gamepad:\n        button: {target}\n\n")


THOR_MAP = ("version: 1\nkind: CapabilityMap\nname: AYN Type 2\nid: ayn2\n\nmapping:\n"
            + entry("Back", "BTN_TL2", "LeftPaddle1") + entry("AYN Key", "KEY_F24", "QuickAccess2"))
POCKET_DS_MAP = ("version: 2\nkind: CapabilityMap\nname: AYANEO Type 10\nid: aya10\n\nmapping:\n"
                 + entry("LC", "BTN3", "LeftPaddle1") + entry("Share looking icon to LeftPaddle2", "BTN2", "LeftPaddle2")
                 + entry("Evil secondary start to QAM2", "BTN7", "QuickAccess2"))
DBUS = "    target_event:\n      dbus: ui_quick2\n"


class AynButton(unittest.TestCase):
    """Which InputPlumber map scripts/ayn-button.sh overrides on each device, and what the override says."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        maps = os.path.join(self.dir, "share", "capability_maps")
        os.makedirs(maps)
        for name, text in (("ayn_type2", THOR_MAP), ("ayaneo_type10", POCKET_DS_MAP)):
            with open(os.path.join(maps, f"{name}.yaml"), "w") as f:
                f.write(text)
        self.etc = os.path.join(self.dir, "etc")
        self.compatible = os.path.join(self.dir, "compatible")

    def device(self, *names):
        with open(self.compatible, "wb") as f:
            f.write(b"".join(n.encode() + b"\0" for n in names))

    def run_sh(self, *args):
        env = dict(os.environ, ARMADALIVE_INPUTPLUMBER_SHARE=os.path.join(self.dir, "share"), ARMADALIVE_INPUTPLUMBER_ETC=self.etc,
                   ARMADALIVE_DT_COMPATIBLE=self.compatible, ARMADALIVE_NO_RELOAD="1")
        return subprocess.run(["sh", SCRIPT, *args], env=env, capture_output=True, text=True)

    def installed(self, name):
        with open(os.path.join(self.etc, "capability_maps.d", f"{name}.yaml")) as f:
            return f.read()

    def test_the_thor_sends_the_ayn_key_to_dbus_and_keeps_the_rest(self):
        self.device("ayn,thor", "qcom,sm8550")
        r = self.run_sh()
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.installed("ayn_type2")
        self.assertIn("event_code: KEY_F24\n          value_type: button\n" + DBUS, text)
        self.assertNotIn("QuickAccess2", text)
        self.assertIn("button: LeftPaddle1", text)
        self.assertFalse(os.path.exists(os.path.join(self.etc, "capability_maps.d", "ayaneo_type10.yaml")))

    def test_the_thor_override_is_what_it_was_before_the_pocket_ds(self):
        self.device("ayn,thor")
        self.run_sh()
        src = os.path.join(self.dir, "share", "capability_maps", "ayn_type2.yaml")
        before = subprocess.run(["sed", "/name: AYN Key/,/button: QuickAccess2/{s/^      gamepad:$/      dbus: ui_quick2/;/button: QuickAccess2/d;}", src],
                                capture_output=True, text=True, check=True).stdout
        self.assertEqual(self.installed("ayn_type2").split("\n", 1)[1], before)

    def test_an_unknown_device_keeps_the_thor_behaviour(self):
        r = self.run_sh("--path")
        self.assertEqual(r.stdout.strip(), os.path.join(self.etc, "capability_maps.d", "ayn_type2.yaml"))

    def test_the_pocket_ds_sends_the_share_icon_key_to_dbus_and_keeps_the_rest(self):
        self.device("ayaneo,pocketds", "qcom,sm8550")
        r = self.run_sh()
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.installed("ayaneo_type10")
        self.assertIn("event_code: BTN2\n          value_type: button\n" + DBUS, text)
        self.assertNotIn("button: LeftPaddle2", text)
        self.assertIn("button: LeftPaddle1", text)
        self.assertIn("button: QuickAccess2", text)   # BTN7 keeps its own mapping
        self.assertFalse(os.path.exists(os.path.join(self.etc, "capability_maps.d", "ayn_type2.yaml")))

    def test_print_shows_the_install_without_writing_it(self):
        self.device("ayaneo,pocketds")
        printed = self.run_sh("--print").stdout
        self.assertFalse(os.path.exists(self.etc))
        self.run_sh()
        self.assertEqual(printed, self.installed("ayaneo_type10"))

    def test_remove_takes_the_device_override_away(self):
        self.device("ayaneo,pocketds")
        self.run_sh()
        r = self.run_sh("--remove")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(os.path.join(self.etc, "capability_maps.d")), [])

    def test_a_changed_system_map_is_left_alone(self):
        self.device("ayaneo,pocketds")
        with open(os.path.join(self.dir, "share", "capability_maps", "ayaneo_type10.yaml"), "w") as f:
            f.write(THOR_MAP.replace("QuickAccess2", "Guide"))
        r = self.run_sh()
        self.assertEqual(r.returncode, 1)
        self.assertIn("not changing anything", r.stderr)
        self.assertFalse(os.path.exists(self.etc))


class AynMap(unittest.TestCase):
    """The app asks the script where the override goes, so its status follows the device."""

    def setUp(self):
        from armadalive import admin
        self.admin = admin
        self.share = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.share)
        admin.ayn_map.cache_clear()
        self.addCleanup(admin.ayn_map.cache_clear)

    def test_the_script_names_the_map(self):
        os.makedirs(os.path.join(self.share, "scripts"))
        shutil.copy(SCRIPT, os.path.join(self.share, "scripts", "ayn-button.sh"))
        compatible = os.path.join(self.share, "compatible")
        with open(compatible, "wb") as f:
            f.write(b"ayaneo,pocketds\0")
        env = dict(ARMADALIVE_DT_COMPATIBLE=compatible, ARMADALIVE_INPUTPLUMBER_ETC="/etc/inputplumber")
        with mock.patch.object(self.admin, "SHARE", self.share), mock.patch.dict(os.environ, env):
            self.assertEqual(self.admin.ayn_map(), "/etc/inputplumber/capability_maps.d/ayaneo_type10.yaml")

    def test_without_the_script_the_thor_map_is_assumed(self):
        with mock.patch.object(self.admin, "SHARE", self.share):
            self.assertEqual(self.admin.ayn_map(), self.admin.AYN_MAP)


if __name__ == "__main__":
    unittest.main()
