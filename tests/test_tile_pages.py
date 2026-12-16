"""The sliding tile pages on System, in a process with a window system of its own (see tile_pages.py)."""
import os, subprocess, sys, unittest


class TilePages(unittest.TestCase):
    def test_tile_pages(self):
        result = subprocess.run([sys.executable, "-m", "tests.tile_pages"], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
