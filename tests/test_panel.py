"""The bottom panel's power state, read from the kernel."""
import os, tempfile, unittest

from tests.common import app  # noqa: F401  (the shared Qt application)
from armadalive import panel


class Lit(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def connector(self, name, dpms):
        os.makedirs(os.path.join(self.root, f"card1-{name}"))
        with open(os.path.join(self.root, f"card1-{name}", "dpms"), "w") as file:
            file.write(dpms + "\n")

    def test_reads_the_kernel_state(self):
        self.connector("DSI-1", "Off")
        self.connector("DSI-2", "On")
        self.assertIs(panel.lit("DSI-1", self.root), False)
        self.assertIs(panel.lit("DSI-2", self.root), True)

    def test_unknown_connector_is_not_an_answer(self):
        self.assertIsNone(panel.lit("DSI-9", self.root))
        self.assertIsNone(panel.lit("", self.root))
        self.assertIsNone(panel.lit("../DSI-1", self.root))

    def test_connector_from_armada_settings(self):
        old = os.environ.get("ARMADA_SECONDARY_CONNECTOR")
        os.environ["ARMADA_SECONDARY_CONNECTOR"] = "DSI-1"
        try:
            self.assertEqual(panel.connector(), "DSI-1")
        finally:
            if old is None:
                del os.environ["ARMADA_SECONDARY_CONNECTOR"]
            else:
                os.environ["ARMADA_SECONDARY_CONNECTOR"] = old

    def test_panel_counts_as_lit_where_it_cannot_be_read(self):
        self.assertTrue(panel.Panel(name="", root=self.root).on)
        self.connector("DSI-1", "Off")
        p = panel.Panel(name="DSI-1", root=self.root)
        self.assertFalse(p.on)
        seen = []
        p.changed.connect(lambda: seen.append(p.on))
        with open(os.path.join(self.root, "card1-DSI-1", "dpms"), "w") as file:
            file.write("On\n")
        p.refresh()
        self.assertEqual(seen, [True])


if __name__ == "__main__":
    unittest.main()
