import json, os, string, subprocess, sys, unittest
from unittest import mock

from tests.common import app, wait_for  # noqa: F401

from armadalive import keyboard as kb, keyboard_layout as layout, steam_keyboard
from tests.keyboard_page import Device, strokes


class Layout(unittest.TestCase):
    def test_every_printable_ascii_character_has_a_key_code(self):
        self.assertEqual(set(layout.US_MAP), set(string.printable[:95]))
        self.assertEqual(layout.US_MAP["?"], (53, True))
        self.assertEqual(layout.US_MAP["\\"], (43, False))

    def test_every_character_can_be_typed_from_some_page(self):
        keys = [k for page in layout.PAGES for k in layout.build(page) if k["action"] == "text"]
        self.assertEqual({k["value"] for k in keys} | {layout.shifted(k["value"]) for k in keys}, set(layout.US_MAP))

    def test_keys_stay_on_the_page_do_not_overlap_and_leave_the_trackpad_free(self):
        for page in layout.PAGES:
            for pad in (True, False):
                with self.subTest(page=page, pad=pad):
                    keys = layout.build(page, pad)
                    self.assertEqual(len({k["id"] for k in keys}), len(keys))
                    for i, a in enumerate(keys):
                        self.assertGreaterEqual(min(a["x"], a["y"]), 0)
                        self.assertLessEqual(a["x"] + a["w"], layout.WIDTH + 0.01)
                        self.assertLessEqual(a["y"] + a["h"], layout.HEIGHT + 0.01)
                        self.assertFalse(pad and a["x"] + a["w"] > layout.PAD_X and a["y"] + a["h"] > layout.FOOTER)
                        for b in keys[i + 1:]:
                            self.assertTrue(a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                                            or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"], (a["id"], b["id"]))

    def test_the_popups_fit_and_open_with_the_first_character_above_the_finger(self):
        for page in layout.PAGES:
            for pad in (True, False):
                for key in (k for k in layout.build(page, pad) if k["alternates"]):
                    with self.subTest(key=key["id"], pad=pad):
                        popup = layout.popup(key)
                        self.assertLessEqual(set(popup["chars"]), set(layout.US_MAP))
                        self.assertEqual(popup["chars"][popup["selected"]], key["alternates"][0])
                        self.assertGreaterEqual(popup["x"], 0)
                        self.assertLessEqual(popup["x"] + popup["w"], layout.WIDTH)
                        left = popup["x"] + popup["selected"] * layout.CELL
                        self.assertLess(abs(left + layout.CELL / 2 - key["x"] - key["w"] / 2), layout.CELL / 2)

    def test_the_gap_between_two_keys_belongs_to_one_of_them(self):
        keys = layout.build()
        q = next(k for k in keys if k["id"] == "char:q")
        for dx in (1, layout.GAP / 2, layout.GAP - 1):
            self.assertIn(layout.hit(keys, q["x"] + q["w"] + dx, q["y"] + 5)["id"], ("char:q", "char:w"))


class Typing(unittest.TestCase):
    def setUp(self):
        self.k = kb.Keyboard()
        self.device = self.k._device = Device()
        self.addCleanup(self.k.reset)

    def key(self, ident):
        key = next(k for k in self.k.keys if k["id"] == ident)
        return key["x"] + key["w"] / 2, key["y"] + key["h"] / 2

    def down(self, ident, finger=0):
        self.assertTrue(self.k.down(finger, *self.key(ident)))

    def tap(self, *idents):
        for ident in idents:
            self.down(ident)
            self.k.up(0)

    def typed(self):
        wait_for(lambda: not self.k._output.isActive() and not self.k._queue)
        out = strokes(self.device.events)
        self.device.events.clear()
        return out

    def test_letters_are_typed_in_order_and_let_go(self):
        self.tap("char:h", "char:i", "char:i")
        self.assertEqual(self.typed(), [(35, ()), (23, ()), (23, ())])

    def test_shift_counts_for_one_key_and_a_double_tap_locks_it_for_letters_only(self):
        self.tap("mod:shift", "char:a", "char:a", "mod:shift", "char:;")
        self.assertEqual(self.typed(), [(30, (42,)), (30, ()), (39, (42,))])
        self.tap("mod:shift", "mod:shift")
        self.assertEqual(self.k.mods["shift"], 2)
        self.tap("char:a", "char:b", "char:;", "mod:shift", "char:a")
        self.assertEqual(self.typed(), [(30, (42,)), (48, (42,)), (39, ()), (30, ())])

    def test_ctrl_from_the_fn_page_works_with_a_letter(self):
        self.tap("header:fn", "mod:ctrl", "header:fn", "char:c", "char:c")
        self.assertEqual(self.typed(), [(46, (29,)), (46, ())])

    def test_caps_lock_does_not_turn_ctrl_c_into_ctrl_shift_c(self):
        self.tap("header:fn", "caps", "mod:ctrl", "header:fn", "char:c", "char:c")
        self.assertEqual(self.typed(), [(46, (29,)), (46, (42,))])

    def test_shift_tab_and_symbols_that_need_shift(self):
        self.tap("mod:shift", "key:15", "page:numbers", "char:@", "page:symbols", "char:{", "char:\\")
        self.assertEqual(self.typed(), [(15, (42,)), (3, (42,)), (26, (42,)), (43, ())])

    def test_a_modifier_held_by_another_finger_counts_and_does_not_stay_on(self):
        self.down("mod:shift", 1)
        self.tap("char:a", "char:b")
        self.k.up(1)
        self.assertEqual(self.k.mods["shift"], 0)
        self.assertEqual(self.typed(), [(30, (42,)), (48, (42,))])

    def test_overlapping_thumbs_keep_the_order_they_went_down(self):
        self.down("char:t", 0)
        self.down("char:o", 1)
        self.k.up(1)
        self.k.up(0)
        self.assertEqual(self.typed(), [(20, ()), (24, ())])

    def test_the_key_the_finger_lifts_from_counts(self):
        self.down("char:t")
        self.k.move(0, *self.key("char:y"))
        self.assertEqual(self.k.pressed, ["char:y"])
        self.k.up(0)
        self.assertEqual(self.typed(), [(21, ())])
        self.k.setSwipe(False)          # then any way counts as one
        self.down("char:t")
        for ident in ("char:y", "char:u", "char:i"):
            self.k.move(0, *self.key(ident))
        self.k.up(0)
        self.assertEqual(self.typed(), [(23, ())])

    def test_a_finger_that_wobbles_over_the_edge_stays_on_its_key(self):
        self.down("char:t")
        key = next(k for k in self.k.keys if k["id"] == "char:t")
        self.k.move(0, key["x"] + key["w"] + layout.GAP, key["y"] + 10)
        self.k.up(0)
        self.assertEqual(self.typed(), [(20, ())])

    def test_lifting_beside_the_keys_or_on_a_mouse_button_or_losing_the_touch_types_nothing(self):
        self.down("char:m")
        self.k.move(0, layout.PAD_X + 100, layout.FOOTER + 100)
        self.k.up(0)
        self.down("char:q")
        self.k.move(0, *self.key("mouse:left"))
        self.k.up(0)
        self.down("char:t")
        self.k.cancel(0)
        self.assertEqual(self.typed(), [])

    def test_sliding_to_and_from_backspace_does_not_delete_twice(self):
        self.down("char:m")
        self.k.move(0, *self.key("key:14"))
        self.k.up(0)
        self.assertEqual(self.typed(), [(14, ())])
        self.down("key:14")
        self.k.move(0, *self.key("char:m"))
        self.assertFalse(self.k._repeat.isActive())
        self.k.up(0)
        self.assertEqual(self.typed(), [(14, ())])

    def hold(self, ident):
        with mock.patch.object(kb, "LONG_PRESS", 20):
            self.down(ident)
        wait_for(lambda: self.k.popup)

    def test_holding_a_key_types_the_character_behind_it(self):
        self.tap("mod:shift")
        self.hold("char:q")
        self.assertEqual((self.k.popup["chars"], self.k.popup["selected"]), (["1"], 0))
        self.k.up(0)
        self.assertEqual((self.k.popup, self.k.mods["shift"]), ({}, 0))
        self.hold("char:a")
        self.k.up(0)
        self.assertEqual(self.typed(), [(2, ()), (3, (42,))])

    def test_sliding_picks_another_character(self):
        self.hold("footer:period")
        popup, (x, y) = self.k.popup, self.key("footer:period")
        self.assertEqual(popup["chars"][popup["selected"]], "?")
        self.k.move(0, popup["x"] + layout.CELL * (popup["selected"] - 0.5), y)      # it opens to the left there
        self.assertEqual(self.k.popup["chars"][self.k.popup["selected"]], "!")
        self.k.up(0)
        self.assertEqual(self.typed(), [(2, (42,))])

    def test_dragging_away_from_the_popup_goes_on_to_the_other_keys(self):
        for ident, target, code in (("char:k", "char:n", 49), ("char:k", "char:a", 30), ("char:z", "char:t", 20), ("char:q", "char:e", 18)):
            with self.subTest(ident=ident, target=target):
                self.hold(ident)
                self.k.move(0, *self.key(target))
                self.assertEqual((self.k.popup, self.k.pressed), ({}, [target]))
                self.k.up(0)
                self.assertEqual(self.typed(), [(code, ())])

    def test_after_dragging_away_resting_on_a_key_opens_its_popup(self):
        self.hold("char:k")
        with mock.patch.object(kb, "LONG_PRESS", 20):
            self.k.move(0, *self.key("char:a"))
        wait_for(lambda: self.k.popup)
        self.assertEqual(self.k.popup["chars"], ["@"])
        self.k.up(0)
        self.assertEqual(self.typed(), [(3, (42,))])

    def test_reaching_the_popup_and_wobbling_on_the_key_keep_it_open(self):
        self.hold("char:k")
        popup, (x, y) = self.k.popup, self.key("char:k")
        for px, py in ((x, y + layout.ROW * 0.6), (x, popup["y"]), (popup["x"], popup["y"] + 10)):
            self.k.move(0, px, py)
            self.assertTrue(self.k.popup)
        self.assertEqual(self.k.popup["chars"][self.k.popup["selected"]], "<")

    def test_the_next_finger_types_what_the_popup_has_selected_first(self):
        self.hold("char:w")
        self.down("char:e", 1)
        self.k.up(1)
        self.k.up(0)
        self.assertEqual(self.typed(), [(3, ()), (18, ())])
        self.assertEqual(self.k.popup, {})

    def test_no_popup_for_shortcuts_and_leaving_the_page_closes_it(self):
        self.hold("char:w")
        self.k.reset()
        self.assertEqual(self.k.popup, {})
        self.tap("header:fn", "mod:ctrl", "header:fn")
        self.down("char:c")
        self.assertFalse(self.k._hold.isActive())

    def test_backspace_repeats_until_the_finger_lifts(self):
        with mock.patch.multiple(kb, REPEAT_DELAY=30, REPEAT_INTERVAL=25):
            self.down("key:14")
            wait_for(lambda: sum(1 for e in self.device.events if e == (14, 1)) >= 3)
            self.k.up(0)
        self.assertFalse(self.k._repeat.isActive())
        self.assertGreaterEqual(len(self.typed()), 3)

    def test_mouse_buttons_stay_down_while_held(self):
        seen = []
        self.k.mouse.connect(lambda which, down: seen.append((which, down)))
        self.down("mouse:left")
        self.assertEqual(seen, [("left", True)])
        self.k.up(0)
        self.down("mouse:right")
        self.k.reset()
        self.assertEqual(seen[1:], [("left", False), ("right", True), ("right", False)])

    def test_leaving_the_page_lets_go_of_everything(self):
        self.tap("mod:shift", "char:a", "char:b")
        self.down("key:14", 3)
        self.k.reset()
        strokes(self.device.events)      # nothing still held
        self.assertEqual((self.k.pressed, self.k.mods["shift"], len(self.k._queue)), ([], 0, 0))
        self.assertFalse(self.k._repeat.isActive())

    def test_keys_typed_before_the_session_knows_the_device_wait_for_it(self):
        k, device = kb.Keyboard(), Device()
        with mock.patch.object(kb, "Virtual", return_value=device) as virtual, mock.patch.object(kb, "DISCOVERY", 60):
            k.open()
            k.down(0, *self.key("char:a"))
            k.up(0)
            self.assertEqual(device.events, [])
            wait_for(lambda: not k._output.isActive())
        self.assertEqual(strokes(device.events), [(30, ())])
        declared = set(virtual.call_args.kwargs["keys"])
        self.assertLessEqual({1, 14, 15, 28, 42, 57, 59, 88, 100, 111, 125}, declared)

    def test_no_uinput_means_a_message_and_no_crash(self):
        k = kb.Keyboard()
        with mock.patch.object(kb, "Virtual", side_effect=PermissionError(13, "Permission denied")):
            k.open()
            k.down(0, *self.key("char:a"))
            k.up(0)
        self.assertIn("uinput", k.error)

    def test_a_write_that_fails_lets_go_and_shows_a_message(self):
        def broken(*_):
            raise OSError(19, "No such device")
        self.device.emit = broken
        self.tap("char:a")
        self.assertIn("No such device", self.k.error)
        self.assertIsNone(self.k._device)


class Swiping(Typing):
    """Words in one go. (The tests above run again with swiping in use before: nothing of it may stay.)"""

    def swipe(self, word, finger=0):
        self.assertTrue(self.k.down(finger, *self.key("char:" + word[0])))
        for a, b in zip(word, word[1:]):
            (ax, ay), (bx, by) = self.key("char:" + a), self.key("char:" + b)
            for i in range(1, 9):
                self.k.move(finger, ax + (bx - ax) * i / 8, ay + (by - ay) * i / 8)
        self.assertEqual((self.k.pressed, bool(self.k.trail)), ([], True))
        self.k.up(finger)
        self.assertEqual(self.k.trail, [])

    def text(self):
        """What the keys typed, with Backspace carried out."""
        chars, out = {value: char for char, value in layout.US_MAP.items()}, ""
        for code, mods in self.typed():
            out = out[:-1] if code == kb.BACKSPACE else out + chars[code, layout.MODIFIERS["shift"] in mods]
        return out

    def test_words_get_spaces_between_them_and_none_before_a_full_stop(self):
        self.swipe("hello")
        self.swipe("people")
        self.tap("footer:period")
        self.tap("mod:shift")
        self.swipe("this")
        self.tap("char:a")
        self.assertEqual(self.text(), "hello people. This a")

    def test_no_space_after_one_that_is_there_or_where_the_text_is_not_known(self):
        self.swipe("hello")
        self.tap("footer:space")
        self.swipe("people")
        self.tap("key:28")
        self.swipe("this")
        self.k.textCursorMoved()
        self.swipe("this")
        self.assertEqual([code for code, _ in self.typed()].count(57), 1)

    def test_caps_lock_makes_capitals(self):
        self.tap("mod:shift", "mod:shift")
        self.swipe("hello")
        self.assertEqual(self.text(), "HELLO")

    def test_backspace_takes_the_word_back_and_then_single_letters(self):
        self.tap("char:a")
        self.swipe("hello")
        self.tap("key:14")
        self.swipe("people")
        self.tap("char:x", "key:14")
        self.assertEqual(self.text(), "a people ")

    def test_another_word_can_be_picked_and_the_first_one_again(self):
        self.tap("char:a")
        self.swipe("hello")
        other = self.k.words[0]
        self.assertEqual((other["y"], other["x"]), (0, 0))
        self.down_at(other)
        self.assertEqual(self.k.words[0]["value"], "hello")
        self.tap("footer:comma")
        self.assertEqual(self.k.words, [])
        self.assertEqual(self.text(), f"a {other['value']},")
        self.swipe("hello")
        for _ in range(2):
            self.down_at(self.k.words[0])
        self.assertEqual(self.text(), " hello")

    def down_at(self, key):
        self.k.down(0, key["x"] + key["w"] / 2, key["y"] + key["h"] / 2)
        self.k.up(0)

    def test_the_choice_ends_after_a_while_and_the_word_stays(self):
        with mock.patch.object(kb, "FIXABLE", 30):
            self.swipe("hello")
        wait_for(lambda: not self.k.words)
        self.text()
        self.tap("key:14")
        self.assertEqual(self.typed(), [(14, ())])

    def test_the_next_finger_ends_the_word_and_a_lost_touch_types_nothing(self):
        self.down("char:h", 3)
        for char in "ello":
            self.k.move(3, *self.key("char:" + char))
        self.down("footer:period", 1)
        self.k.up(1)
        self.k.up(3)
        self.assertEqual(self.text(), "hello.")
        self.down("char:h")
        self.k.move(0, *self.key("char:o"))
        self.k.cancel(0)
        self.assertEqual((self.typed(), self.k.trail), ([], []))

    def test_no_swipe_with_ctrl_on_other_pages_or_after_a_popup(self):
        self.tap("header:fn", "mod:ctrl", "header:fn")
        self.down("char:h")
        self.k.move(0, *self.key("char:o"))
        self.k.up(0)
        self.assertEqual(self.typed(), [(24, (29,))])
        self.hold("char:k")
        self.k.move(0, *self.key("char:a"))
        self.k.move(0, *self.key("char:t"))
        self.k.up(0)
        self.assertEqual(self.typed(), [(20, ())])


class Controller(Typing):
    """The buttons, as InputPlumber names them. (And fingers type as always meanwhile.)"""

    def setUp(self):
        super().setUp()
        self.k.setPadKeys(True)

    def press(self, *names):
        for name in names:
            self.k.padKey("ui_" + name, True)
            self.k.padKey("ui_" + name, False)

    def test_every_key_can_be_reached_and_none_leads_astray(self):
        for page in layout.PAGES:
            for pad in (True, False):
                self.k._page, self.k._pad = page, pad
                self.k._rebuild()
                found, todo = set(), [self.k._cursor]
                while todo:
                    key = todo.pop()
                    if key["id"] not in found:
                        found.add(key["id"])
                        middle = key["x"] + key["w"] / 2
                        todo += [layout.step(self.k._reachable(), key, way, middle) for way in ("left", "right", "up", "down")]
                self.assertEqual(found, {k["id"] for k in self.k.keys if k["action"] != "mouse"})

    def test_the_cursor_types_and_up_and_down_end_where_they_began(self):
        self.assertEqual(self.k.cursor, "char:g")
        self.press("accept", "right", "accept", "down", "down", "down", "up", "up", "up", "accept")
        self.assertEqual(self.typed(), [(34, ()), (35, ()), (35, ())])

    def test_the_other_buttons(self):
        self.press("context", "action", "r2", "l1", "r1", "l2", "accept", "accept")
        self.assertEqual(self.typed(), [(14, ()), (57, ()), (28, ()), (105, ()), (106, ()), (34, (42,)), (34, ())])
        gone = []
        self.k.dismissed.connect(lambda: gone.append(1))
        self.press("back", "guide", "quick2")
        self.assertEqual((gone, self.typed()), ([1, 1], []))

    def test_a_held_direction_goes_on(self):
        with mock.patch.multiple(kb, STEP_DELAY=20, STEP_INTERVAL=10):
            self.k.padKey("ui_right", True)
            wait_for(lambda: self.k.cursor == "char:;")
            self.k.padKey("ui_right", False)
        self.assertFalse(self.k._stepping.isActive())

    def test_holding_a_offers_the_characters_behind_the_key(self):
        self.press("down")
        cursor = self.k.cursor
        with mock.patch.object(kb, "LONG_PRESS", 20):
            self.k.padKey("ui_accept", True)
        wait_for(lambda: self.k.popup)
        self.press("right", "left", "up")
        self.assertEqual(self.k.cursor, cursor)
        chosen = self.k.popup["chars"][self.k.popup["selected"]]
        self.k.padKey("ui_accept", False)
        code, shift = layout.US_MAP[chosen]
        self.assertEqual(self.typed(), [(code, (42,) if shift else ())])

    def test_the_cursor_survives_another_page_and_the_words_of_a_swipe(self):
        self.k.padKey("ui_down", True)
        self.k.padKey("ui_down", False)
        self.press("down", "left", "left")
        self.assertEqual(self.k.cursor, "page:numbers")
        self.press("accept")
        self.assertIn(self.k.cursor, [k["id"] for k in self.k.keys])
        self.press("accept")
        self.down("char:h")
        for char in "ello":
            self.k.move(0, *self.key("char:" + char))
        self.k.up(0)
        self.press("up", "up", "up", "up")
        self.assertEqual(self.k.cursor, "word:0")
        self.k.textCursorMoved()
        self.assertNotIn("word", self.k.cursor)

    def test_mouse_buttons_stay_down_while_held(self):
        self.k.setPadKeys(False)            # they are not there otherwise
        super().test_mouse_buttons_stay_down_while_held()

    def test_the_mouse_buttons_make_room_for_what_the_buttons_do(self):
        self.assertFalse(self.k.down(0, *self.key("mouse:left")))
        self.k.setPadKeys(False)
        self.down("mouse:left")

    def test_given_back_nothing_stays_held(self):
        self.k.padKey("ui_context", True)
        self.k.padKey("ui_left", True)
        self.assertTrue(self.k._repeat.isActive())
        self.k.setPadKeys(False)
        self.assertEqual((self.k.cursor, self.k.pressed, self.k._repeat.isActive(), self.k._stepping.isActive()), ("", [], False, False))
        self.typed()
        self.press("accept")
        self.assertEqual(self.typed(), [])


class SteamKeyboard(unittest.TestCase):
    def setUp(self):
        self.sent = []
        patch = mock.patch.object(steam_keyboard, "eval_js", lambda js, done, timeout: self.sent.append((json.loads("{" + js.rsplit("({", 1)[1][:-1]), done)))
        patch.start()
        self.addCleanup(patch.stop)
        self.s = steam_keyboard.SteamKeyboard()
        self.asked = []
        self.s.asked.connect(lambda: self.asked.append(1))
        self.addCleanup(self.s._timer.stop)

    def answer(self, action, **value):
        request, done = self.sent.pop(0)
        self.assertEqual(request["action"], action)
        done(dict(dict(active=True, blocked=0), **value) if value is not None else None)
        return request

    def test_the_release_waits_for_the_renewal(self):
        self.s.setBlocked(True)
        self.assertTrue(self.s._timer.isActive())
        self.s.setBlocked(False)
        self.assertEqual(len(self.sent), 1)
        self.answer("renew")
        self.assertFalse(self.s._timer.isActive())
        self.assertFalse(self.answer("release", active=False)["replay"])

    def test_the_button_layout_is_passed_on_when_it_changes(self):
        seen = []
        self.s.swappedChanged.connect(seen.append)
        self.s.setBlocked(True)
        self.answer("renew", swapped=True)
        self.answer("wait", swapped=True)
        self.sent.clear()
        self.s._sync()
        self.answer("renew", swapped=False)
        self.assertEqual(seen, [True, False])

    def test_steam_asking_is_passed_on_once(self):
        self.s.setBlocked(True)
        self.answer("renew")
        self.answer("wait", blocked=2, changes=2, open=True)          # Steam asks in several ways at once
        self.assertEqual(self.asked, [1])
        self.assertEqual(self.answer("wait", blocked=2, changes=2, open=True)["since"], 2)        # nothing new for 20 s
        self.assertEqual(self.asked, [1])
        self.answer("wait", blocked=3, changes=3, open=True)
        self.assertEqual(self.asked, [1, 1])

    def open(self, **more):
        closed = []
        self.s.closed.connect(lambda: closed.append(1))
        self.s.setBlocked(True)
        self.answer("renew")
        self.answer("wait", blocked=1, changes=1, open=True, **more)
        return closed

    def test_the_end_is_passed_on_when_steam_hides_its_keyboard(self):
        closed = self.open()
        self.answer("wait", blocked=1, changes=2, open=False)
        self.assertEqual(closed, [])
        wait_for(lambda: closed)
        self.assertEqual((self.asked, closed), ([1], [1]))

    def test_the_next_text_field_keeps_the_page_open(self):
        closed = self.open()
        self.answer("wait", blocked=1, changes=2, open=False)
        self.answer("wait", blocked=2, changes=3, open=True)
        self.assertFalse(self.s._closing.isActive())
        self.assertEqual(closed, [])

    def test_enter_closes_it_only_where_steams_own_would_close(self):
        self.open(enter=False)
        self.s.entered()
        self.assertFalse(self.s._closing.isActive())
        self.answer("wait", blocked=2, changes=2, open=True, enter=True)
        self.s.entered()
        self.assertTrue(self.s._closing.isActive())
        self.answer("wait", blocked=3, changes=3, open=True, enter=True)     # the same game asks again
        self.assertFalse(self.s._closing.isActive())
        self.assertEqual(self.asked, [1, 1, 1])

    def test_listening_starts_over_after_steam_restarted(self):
        self.s.setBlocked(True)
        self.answer("renew")
        self.answer("wait", blocked=4, changes=4, open=True)
        self.answer("wait", active=False)
        self.assertEqual(self.sent, [])
        self.s._sync()
        self.answer("renew")
        self.assertEqual(self.answer("wait", blocked=0)["since"], 0)
        self.assertEqual(self.asked, [1])

    def test_steams_keyboard_comes_after_all_when_the_page_cannot(self):
        self.s.setBlocked(True)
        self.answer("renew")
        self.sent.clear()
        self.s.standAside()
        self.assertTrue(self.answer("release", active=False)["replay"])
        self.assertFalse(self.s._timer.isActive())
        self.s._aside.stop()
        self.s._update()
        self.answer("renew")


class Page(unittest.TestCase):
    def test_fingers_on_the_page_reach_the_keys_and_the_trackpad(self):
        result = subprocess.run([sys.executable, "-m", "tests.keyboard_page"], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Error", result.stderr)


if __name__ == "__main__":
    unittest.main()
