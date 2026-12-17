"""steam_keyboard.js against a stand-in for Steam's keyboard manager, which is written after the original (December 2026)."""
import json, os, unittest

from tests.common import app  # noqa: F401
from PySide6.QtQml import QJSEngine

import armadalive

STEAM = r"""
var now = 0, timers = [], tasks = [], dismissed = 0;
globalThis.performance = { now: () => now };
globalThis.setInterval = f => timers.push(f);
globalThis.clearInterval = i => { timers[i - 1] = null };
globalThis.setTimeout = () => 0;
globalThis.queueMicrotask = f => tasks.push(f);
globalThis.SteamClient = { Input: { ModalKeyboardDismissed: () => { dismissed++ } } };
function tick(ms) { now += ms; for (const f of timers.slice()) if (f) f(); for (const f of tasks.splice(0)) f() }
class Manager {
    constructor() { this.open = { Value: false }; this.m_currentVirtualKeyboardRef = null; this.m_bDismissOnEnter = false }
    get IsShowingVirtualKeyboard() { return this.open }
    SetVirtualKeyboardVisible() { this.SetVirtualKeyboardShownInternal(true) }
    SetVirtualKeyboardHidden() { this.SetVirtualKeyboardShownInternal(false) }
    SetVirtualKeyboardShownInternal(on) { if (!on) this.m_currentVirtualKeyboardRef = null; this.open.Value = on }
    SetActiveVirtualKeyboardTarget(ref, props) { this.m_currentVirtualKeyboardRef = ref }
    ShowVirtualKeyboard(ref, props, modal) { this.m_currentVirtualKeyboardRef = ref; this.SetVirtualKeyboardVisible() }
    field() {
        const ref = { focus: () => this.ShowVirtualKeyboard(ref, {}, false), blur: () => { if (this.m_currentVirtualKeyboardRef === ref) this.SetVirtualKeyboardHidden() },
                      BIsActive: () => this.m_currentVirtualKeyboardRef === ref && this.open.Value,
                      unmount: () => { if (ref.BIsActive()) this.SetVirtualKeyboardHidden() } }
        return ref
    }
}
class Doc {
    constructor() { this.all = []; this.body = { appendChild: e => { this.all.push(e) } } }
    createElement() { const e = { style: {}, remove: () => { this.all = this.all.filter(x => x !== e) } }; return e }
    getElementById(id) { return this.all.find(e => e.id === id) || null }
    // Steam's own question when an arrow key comes: does it belong to the text?
    arrowsStay() { return this.all.some(e => e.className.split(" ").includes("gpfocus") && e.className.split(" ").some(c => c.includes("virtualkeyboard"))) }
}
class Win {
    constructor() { this.VirtualKeyboardManager = new Manager(); this.LocationPathName = "/library"; this.BrowserWindow = { document: new Doc() } }
    IsMainGamepadUIWindow() { return true }
    NavigateWithoutChangingFocus(path) { this.LocationPathName = path }
}
var win = new Win(), m = win.VirtualKeyboardManager;
globalThis.SteamUIStore = { ActiveWindowInstance: win, WindowStore: { SteamUIWindows: [win] } };
"""


class Script(unittest.TestCase):
    def setUp(self):
        self.engine = QJSEngine()
        with open(os.path.join(os.path.dirname(armadalive.__file__), "steam_keyboard.js")) as file:
            self.script = file.read().strip()
        self.engine.globalObject().setProperty("globalThis", self.engine.globalObject())
        self.js(STEAM)
        self.assertTrue(self.request("renew", ttlMs=5000)["active"])

    def js(self, code):
        value = self.engine.evaluate(code)
        self.assertFalse(value.isError(), value.toString())
        return value.toVariant()

    def request(self, action, **more):
        return json.loads(self.js(f"JSON.stringify(({self.script})({json.dumps(dict(more, action=action, owner='a'))}))"))

    def state(self):
        status = self.request("status")
        return status["blocked"], status["open"], self.js("m.open.Value")

    def test_the_button_layout_follows_the_controller_used_last(self):
        self.assertIs(self.request("status")["swapped"], False)         # no such store
        self.js("var pads = [], store = globalThis.ControllerStore = { GetControllers: () => pads, m_nLastValidActiveControllerIndex: 1 }; 0")
        self.assertIs(self.request("status")["swapped"], False)
        self.js("pads.push({nControllerIndex: 0, bUseReversedLayout: true, bNintendoLayout: false}); 0")
        self.assertIs(self.request("status")["swapped"], True)
        self.js("pads.push({nControllerIndex: 1, bUseReversedLayout: false, bNintendoLayout: false}); 0")
        self.assertIs(self.request("status")["swapped"], False)
        self.js("pads[1].bNintendoLayout = true")                       # a Nintendo controller: A is on the right already
        self.assertIs(self.request("status")["swapped"], True)

    def test_a_text_field_asks_and_leaving_it_closes(self):
        self.js("var f = m.field(); f.focus()")
        self.assertEqual(self.state(), (1, True, False))
        self.js("f.blur()")
        self.assertEqual(self.state(), (1, False, False))

    def test_arrow_keys_stay_in_the_text_only_while_it_is_waited_for(self):
        stay = lambda: (self.js("win.BrowserWindow.document.arrowsStay()"), self.js("win.BrowserWindow.document.all.length"))      # noqa: E731
        self.assertEqual(stay(), (False, 0))
        self.js("var f = m.field(); f.focus(); f.focus()")
        self.assertEqual(stay(), (True, 1))
        self.js("f.blur()")
        self.assertEqual(stay(), (False, 0))
        self.js("f.focus(); tick(6000)")            # ArmadaLive is gone
        self.assertEqual(stay(), (False, 0))

    def test_a_text_field_that_vanishes_closes_too(self):
        self.js("var f = m.field(); f.focus(); f.unmount()")
        self.assertEqual(self.state(), (1, False, False))

    def test_hiding_what_was_never_asked_for_is_no_news(self):
        self.js("m.SetVirtualKeyboardHidden()")
        self.assertEqual(self.request("status")["changes"], 0)

    def test_over_a_game_it_asks_is_dismissed_and_tells_about_enter(self):
        self.js("m.m_bDismissOnEnter = true; m.SetVirtualKeyboardHidden(); win.NavigateWithoutChangingFocus('/keyboard'); tick(0)")
        self.assertEqual(self.state(), (1, True, False))
        self.assertTrue(self.request("status")["enter"])
        self.assertEqual(self.js("[win.LocationPathName, dismissed]"), ["/library", 1])
        self.js("m.SetVirtualKeyboardHidden()")
        self.assertFalse(self.state()[1])
        self.js("m.field().focus()")        # a field of Steam's own afterwards
        self.assertFalse(self.request("status")["enter"])

    def test_the_text_box_of_a_game_stays_and_closes_with_its_page(self):
        self.js("win.NavigateWithoutChangingFocus('/gameapiosk'); tick(250)")
        self.assertEqual(self.js("[win.LocationPathName, dismissed]"), ["/gameapiosk", 0])
        self.assertTrue(self.state()[1])
        self.js("win.LocationPathName = '/library'; tick(250)")
        self.assertFalse(self.state()[1])

    def test_without_renewal_steam_is_as_it_was(self):
        self.js("var f = m.field(); f.focus(); tick(6000)")
        self.assertEqual(self.request("status"), {"active": False})
        self.assertFalse(self.js("f.BIsActive() || m.hasOwnProperty('ShowVirtualKeyboard') || win.hasOwnProperty('NavigateWithoutChangingFocus')"))
        self.js("f.focus()")
        self.assertTrue(self.js("m.open.Value && f.BIsActive()"))

    def test_a_release_can_show_what_was_held_back(self):
        self.js("m.field().focus()")
        self.request("release", replay=True)
        self.assertTrue(self.js("m.open.Value"))


if __name__ == "__main__":
    unittest.main()
