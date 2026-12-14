import subprocess, unittest
from types import SimpleNamespace
from unittest import mock

from armadalive import settings


class RgbSupport(unittest.TestCase):
    """armada-rgb supported decides whether the stick LEDs exist: on a device without them (AYANEO Pocket DS) nothing is saved,
    so following the theme would write the same colour again and again."""

    def setUp(self):
        settings.rgb_supported.cache_clear()
        self.addCleanup(settings.rgb_supported.cache_clear)

    def answer(self, outcome):
        def run(*args, **kwargs):
            if isinstance(outcome, BaseException):
                raise outcome
            return SimpleNamespace(returncode=outcome)
        return mock.patch.object(settings.subprocess, "run", side_effect=run)

    def test_a_lighting_profile_means_supported(self):
        with self.answer(0):
            self.assertTrue(settings.rgb_supported())

    def test_exit_1_means_no_lighting_profile(self):
        with self.answer(1):
            self.assertFalse(settings.rgb_supported())

    def test_an_armada_rgb_without_the_command_keeps_the_leds(self):
        with self.answer(2):
            self.assertTrue(settings.rgb_supported())

    def test_no_armada_rgb_means_no_leds(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("armada-rgb", 5)):
            settings.rgb_supported.cache_clear()
            with self.answer(error):
                self.assertFalse(settings.rgb_supported())

    def test_asked_once(self):
        with self.answer(1) as run:
            settings.rgb_supported()
            settings.rgb_supported()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ["armada-rgb", "supported"])

    def test_the_state_carries_the_answer(self):
        with self.answer(1), mock.patch.multiple(settings, read_power=lambda: {}, read_rgb=lambda: {}), \
                mock.patch.object(settings.privileged, "available", return_value=True):
            state = settings._read_state({}, dict(id="pocketds"))
        self.assertIs(state["rgbSupported"], False)
        self.assertEqual(state["rgb"], {})


if __name__ == "__main__":
    unittest.main()
