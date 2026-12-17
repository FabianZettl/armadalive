import os, tempfile, unittest
from unittest import mock

from tests.common import app, wait_for
from armadalive import padkeys


class PadKeys(unittest.TestCase):
    """The commands are collected and answered by hand: a test never touches the real controller."""

    def setUp(self):
        self.mark = os.path.join(tempfile.mkdtemp(), "mark")
        for patch in (mock.patch.object(padkeys, "MARK", self.mark), mock.patch.object(padkeys, "QDBusConnection")):
            patch.start()
            self.addCleanup(patch.stop)
        self.p = padkeys.PadKeys()
        self.calls = []
        self.p._run = lambda args, done: self.calls.append(("set-property", args[-1], done) if "set-property" in args else ("get-property", "", done))
        self.seen = []
        self.p.input.connect(lambda name, down: self.seen.append((name, down)))
        self.addCleanup(self.p._retry.stop)

    def answer(self, kind, value="", ok=True, text=""):
        got, wrote, done = self.calls.pop(0)
        self.assertEqual((got, wrote), (kind, value))
        done(ok, text)

    def mode(self, value):
        self.p.propertiesChanged("", {"InterceptMode": value}, [])

    def take(self):
        self.p.setWanted(True)
        self.answer("get-property", text="u 0\n")
        self.answer("set-property", "3")
        self.mode(3)

    def test_the_buttons_come_only_while_they_are_wanted(self):
        self.p.inputEvent("ui_accept", 1.0)
        self.assertEqual((self.seen, self.calls), ([], []))
        self.take()
        self.assertTrue(self.p.active and os.path.exists(self.mark))
        self.p.inputEvent("ui_accept", 1.0)
        self.p.inputEvent("ui_accept", 0.0)
        self.assertEqual(self.seen, [("ui_accept", True), ("ui_accept", False)])
        self.p.setWanted(False)
        self.mode(0)
        self.answer("set-property", "0")
        self.assertFalse(self.p.active or os.path.exists(self.mark))
        self.assertEqual(self.calls, [])

    def test_the_nintendo_layout_trades_a_and_b_and_x_and_y(self):
        self.take()
        self.p.setSwapped(True)
        for name in ("ui_accept", "ui_back", "ui_action", "ui_context", "ui_up", "ui_l1"):
            self.p.inputEvent(name, 1.0)
        self.assertEqual([name for name, _ in self.seen], ["ui_back", "ui_accept", "ui_context", "ui_action", "ui_up", "ui_l1"])

    def test_another_program_keeps_the_controller(self):
        self.p.setWanted(True)
        self.answer("get-property", text="u 2\n")
        self.assertEqual((self.p.active, self.calls), (False, []))
        self.mode(0)                                    # it is done
        self.answer("get-property", text="u 0\n")
        self.answer("set-property", "3")
        self.assertTrue(self.p.active)
        self.mode(2)                                    # and takes it again
        self.assertFalse(self.p.active or os.path.exists(self.mark))
        self.p.setWanted(False)                         # not ours to give back
        self.assertEqual(self.calls, [])

    def test_taken_by_another_program_in_the_same_moment(self):
        self.p.setWanted(True)
        self.answer("get-property", text="u 0\n")
        self.mode(2)
        self.answer("set-property", "3")
        self.assertFalse(self.p.active)

    def test_no_longer_wanted_before_it_was_there(self):
        self.p.setWanted(True)
        self.answer("get-property", text="u 0\n")
        self.p.setWanted(False)
        self.answer("set-property", "3")
        self.answer("set-property", "0")
        self.assertFalse(self.p.active)

    def test_giving_it_back_is_tried_again(self):
        self.take()
        self.p.setWanted(False)
        self.answer("set-property", "0", ok=False)
        self.assertTrue(self.p._retry.isActive() and os.path.exists(self.mark))
        self.p._sync()
        self.answer("set-property", "0")
        self.assertFalse(self.p.active)

    def test_without_inputplumber_nothing_happens(self):
        self.p.setWanted(True)
        self.answer("get-property", ok=False)
        self.assertEqual((self.p.active, self.calls), (False, []))

    def test_quitting_while_it_is_being_taken(self):
        p = padkeys.PadKeys()
        with mock.patch.object(padkeys, "command", lambda *args: ["sh", "-c", "echo u 0; sleep 0.1", *args]):
            p.setWanted(True)
            wait_for(lambda: os.path.exists(self.mark))
            p.close()
        self.assertFalse(p.active or os.path.exists(self.mark))
        app.processEvents()

    def test_quitting_gives_it_back(self):
        self.take()
        with mock.patch.object(padkeys.subprocess, "run") as run:
            self.p.close()
            self.assertEqual(run.call_args.args[0][-2:], ["u", "0"])
            self.assertFalse(os.path.exists(self.mark))
            run.reset_mock()
            self.p.close()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
