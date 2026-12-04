import os, stat, subprocess, tempfile, threading, time, unittest

RUN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "run.sh")


class RunSh(unittest.TestCase):
    """Which display scripts/run.sh picks: the bottom session, its X11 side, or the desktop's own session."""

    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def sock(self, name):
        # The launcher checks the inode type and does not connect to it.
        os.mknod(os.path.join(self.dir, name), stat.S_IFSOCK | 0o600)

    def run_sh(self, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")}
        env.update(XDG_RUNTIME_DIR=self.dir, ARMADALIVE_DRY_RUN="1", **extra)
        return subprocess.run(["sh", RUN], env=env, capture_output=True, text=True)

    def test_the_bottom_session_is_used_as_it_is(self):
        self.sock("armada-plasma-bottom")
        self.sock("wayland-0")
        r = self.run_sh(WAYLAND_DISPLAY="armada-plasma-bottom", QT_QPA_PLATFORM="wayland")
        self.assertIn("windowed=\n", r.stdout + "\n")
        self.assertIn("wayland=armada-plasma-bottom", r.stdout)

    def test_a_dead_bottom_session_falls_back_to_its_x11_side(self):
        with open(os.path.join(self.dir, "armada-bottom-env"), "w") as f:
            f.write("DISPLAY=:2\n")
        r = self.run_sh(ARMADALIVE_X11_AFTER="0")
        self.assertIn("platform=xcb", r.stdout)
        self.assertIn("display=:2", r.stdout)
        self.assertNotIn("--windowed", r.stdout)

    def test_at_boot_the_plasma_session_is_waited_for_before_the_x11_side_is_used(self):
        with open(os.path.join(self.dir, "armada-bottom-env"), "w") as f:     # the bottom gamescope is up, its Plasma session is not yet
            f.write("DISPLAY=:2\n")
        threading.Thread(target=lambda: (time.sleep(1.5), self.sock("armada-plasma-bottom")), daemon=True).start()
        r = self.run_sh(ARMADALIVE_X11_AFTER="10", ARMADALIVE_WAIT="20", WAYLAND_DISPLAY="armada-plasma-bottom", QT_QPA_PLATFORM="wayland")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("wayland=armada-plasma-bottom", r.stdout)
        self.assertNotIn("platform=xcb", r.stdout)

    def test_fallback_hands_off_to_plasma_within_the_same_service_start(self):
        with open(os.path.join(self.dir, "armada-bottom-env"), "w") as f:
            f.write("DISPLAY=:2\n")
        fake = os.path.join(self.dir, "fakepython")
        with open(fake, "w") as f:
            f.write("""#!/bin/sh
[ "$1" = "-c" ] && exit 0
if [ "$QT_QPA_PLATFORM" = wayland ]; then
    printf '%s|%s|%s\\n' "$WAYLAND_DISPLAY" "${DISPLAY-unset}" "$NOTIFY_SOCKET"
    exit 0
fi
touch "$XDG_RUNTIME_DIR/x11-started"
exec sleep 15
""")
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "ARMADALIVE_DRY_RUN")}
        env.update(XDG_RUNTIME_DIR=self.dir, ARMADALIVE_PYTHON=fake, ARMADALIVE_X11_AFTER="0",
                   ARMADALIVE_WATCH="0.1", ARMADALIVE_WAIT="5", NOTIFY_SOCKET="@fixture")
        with subprocess.Popen(["sh", RUN], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as app:
            started = os.path.join(self.dir, "x11-started")
            deadline = time.monotonic() + 5
            while not os.path.exists(started) and app.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.sock("armada-plasma-bottom")
            stdout, stderr = app.communicate(timeout=10)
        self.assertTrue(os.path.exists(started), stderr)
        self.assertEqual(app.returncode, 0, stderr)
        self.assertEqual(stdout.strip(), "armada-plasma-bottom|unset|@fixture")

    def test_desktop_mode_shows_a_window_in_the_desktops_session(self):
        self.sock("wayland-0")
        r = self.run_sh(WAYLAND_DISPLAY="armada-plasma-bottom", QT_QPA_PLATFORM="wayland")   # what the unit sets
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("platform=wayland wayland=wayland-0", r.stdout)
        self.assertIn("windowed=--windowed", r.stdout)

    def test_game_mode_still_starting_fails_so_the_unit_retries_instead_of_ending_quietly(self):
        open(os.path.join(self.dir, "armada-bottom-screen-active"), "w").close()   # the bottom session unit has started, no socket yet
        self.sock("wayland-0")                                                      # must not be taken for desktop mode
        r = self.run_sh(ARMADALIVE_WAIT="0")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("platform=", r.stdout)

    def test_nothing_to_show_it_on_fails_so_the_unit_retries_instead_of_ending_quietly(self):
        r = self.run_sh(ARMADALIVE_WAIT="0")   # boot: neither session is there yet; exit 0 would count as success and never be retried
        self.assertEqual(r.returncode, 1)
        self.assertIn("tries again", r.stderr)

    def test_a_session_that_appears_while_waiting_is_taken(self):
        threading.Thread(target=lambda: (time.sleep(1.5), self.sock("armada-plasma-bottom")), daemon=True).start()
        r = self.run_sh(ARMADALIVE_WAIT="10", WAYLAND_DISPLAY="armada-plasma-bottom", QT_QPA_PLATFORM="wayland")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("wayland=armada-plasma-bottom", r.stdout)


if __name__ == "__main__":
    unittest.main()
