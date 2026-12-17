/* Hold back Steam's on-screen keyboard and tell when it was asked for and when it would have gone again, so that the Keyboard page can stand in. Run in Steam's SharedJSContext by steam_keyboard.py.
 * From Thor Ergo by seekingalphacrawler / Armada Dual Screen Input by sa1utyeggs (MIT, see CREDITS.md). No Steam files or settings are
 * changed, and no text is read. Input: {action, owner, ttlMs, since, replay}. The timer lives in Steam, so if ArmadaLive stops, the block ends by itself.
 */
(function (request) {
  "use strict";
  const key = "__armadaLiveKeyboardGuard";
  const root = globalThis;
  let state = root[key];
  if (request.action === "release") {
    if (state && state.owner === request.owner) {
      const last = state.last;
      state.restore();
      if (request.replay && last) last();   // nobody took over: let Steam show its own after all
    }
    return {active: false};
  }
  if (request.action === "status") {
    return state ? state.status() : {active: false};
  }
  if (request.action === "wait") {          // answers when the keyboard is asked for, or after a while
    if (!state || state.owner !== request.owner) return {active: false};
    if (state.changes !== request.since) return state.status();
    return new Promise(resolve => {
      const done = () => resolve(state.status());
      state.waiters.push(done);
      setTimeout(done, 20000);
    });
  }
  if (request.action !== "renew") throw new Error("Unknown guard action");
  if (state && state.owner !== request.owner) state.restore();
  state = root[key];
  if (!state) {
    const store = root.SteamUIStore;
    if (!store?.WindowStore || !store?.ActiveWindowInstance?.VirtualKeyboardManager)
      return {active: false, reason: "Steam keyboard manager unavailable"};
    state = {
      owner: request.owner, active: true, expires: 0, timer: null,
      entries: [], wins: [], windows: 0, seen: new WeakSet(), blocked: 0, errors: 0, waiters: [], last: null,
      changes: 0, open: false, enter: false, box: null,
      asked(manager, again) {
        this.blocked++;
        this.changes++;
        this.open = true;
        this.enter = !!manager?.m_bDismissOnEnter;
        if (again) this.last = again;
        this.fence();
        this.wake();
      },
      hidden() {
        if (!this.open) return;
        this.open = false;
        this.box = null;
        this.changes++;
        this.fence();
        this.wake();
      },
      // An arrow key at the end of the text goes to the next thing on the screen, which would end the typing, unless Steam finds the focus in its
      // own keyboard: then arrows stay in the text. This stands in for that keyboard, unseen, as long as a text is waited for.
      fence() {
        for (const win of this.wins) {
          try {
            const doc = win.BrowserWindow?.document, there = doc?.getElementById(key);
            if (!doc?.body || !!there === this.open) continue;
            if (there) { there.remove(); continue; }
            const mark = doc.createElement("div");
            mark.id = key;
            mark.className = "gpfocus armadalive-virtualkeyboard";
            mark.style.display = "none";
            doc.body.appendChild(mark);
          } catch (_) { this.errors++; }
        }
      },
      // What Steam notes down when it shows the keyboard for a text field. Without it, leaving the field would not hide anything.
      adopt(manager, ref, props) {
        if (!ref || typeof manager.SetActiveVirtualKeyboardTarget !== "function") return;
        manager.SetActiveVirtualKeyboardTarget(ref, props);
        if (typeof ref.BIsActive === "function" && !this.entries.some(e => e.object === ref))
          this.patch(ref, "BIsActive", (guard, original) =>
            guard.open && manager.m_currentVirtualKeyboardRef === ref || original.call(ref));
      },
      wake() { for (const done of this.waiters.splice(0)) done(); },
      live() { return this.active && performance.now() < this.expires; },
      status() {
        return {active: this.live(), owner: this.owner, windows: this.windows,
          blocked: this.blocked, errors: this.errors, changes: this.changes, open: this.open, enter: this.enter, swapped: this.swapped()};
      },
      // Whether A and B, X and Y trade places: "Use Nintendo Button Layout" of the controller used last, by the same rule as Steam's own UI
      swapped() {
        try {
          const all = [...root.ControllerStore.GetControllers()], last = root.ControllerStore.m_nLastValidActiveControllerIndex;
          const pad = all.find(c => c.nControllerIndex === last) || all[0];
          return !!pad && !!pad.bUseReversedLayout !== !!pad.bNintendoLayout;
        } catch (_) { return false; }
      },
      restore() {
        this.active = false;
        this.open = false;
        this.fence();
        clearInterval(this.timer);
        for (const entry of this.entries.reverse()) {
          // Leave later third-party patches intact. Any nested copy of our
          // wrapper becomes transparent because active is now false.
          if (entry.object[entry.name] === entry.wrapper) {
            if (entry.descriptor) Object.defineProperty(entry.object, entry.name, entry.descriptor);
            else delete entry.object[entry.name];
          }
        }
        if (root[key] === this) delete root[key];
        this.wake();
      },
      patch(object, name, handler) {
        const original = object[name];
        if (typeof original !== "function") throw new Error("Incompatible keyboard method");
        const descriptor = Object.getOwnPropertyDescriptor(object, name);
        const guard = this;
        const wrapper = function (...args) {
          if (!guard.live()) return original.apply(this, args);
          return handler.call(this, guard, original, args);
        };
        Object.defineProperty(object, name, {value: wrapper, configurable: true, writable: true});
        this.entries.push({object, name, original, descriptor, wrapper});
      },
      cancel() {
        // Wait for the original native message handler's stack to finish.
        // This is Steam's own cancel path; no text is read or submitted.
        queueMicrotask(() => {
          try {
            root.SteamClient.Input.ModalKeyboardDismissed();
          } catch (_) { this.errors++; }
        });
      },
      scan() {
        // the text box of a game has no keyboard of its own to hide: it is over when its page is gone
        if (this.box) {
          const there = this.box.win.LocationPathName === "/gameapiosk";
          if (there) this.box.seen = true;
          else if (this.box.seen) this.hidden();
        }
        const windows = new Set([
          store.ActiveWindowInstance, ...(store.WindowStore.SteamUIWindows || []),
        ]);
        for (const win of windows) {
          if (!win || this.seen.has(win) ||
              !(win.IsMainGamepadUIWindow?.() || win.IsGamepadUIOverlayWindow?.())) continue;
          const manager = win.VirtualKeyboardManager;
          if (!manager || typeof win.NavigateWithoutChangingFocus !== "function") continue;
          // Validate all methods before patching this window.
          const methods = ["ShowVirtualKeyboard", "SetVirtualKeyboardVisible", "SetVirtualKeyboardShownInternal"];
          if (!methods.every(name => typeof manager[name] === "function") ||
              typeof manager.SetVirtualKeyboardHidden !== "function") continue;
          this.seen.add(win);
          this.wins.push(win);
          this.windows++;
          // Hide an already-open keyboard once using its normal cleanup.
          // Do not repeatedly dismiss keyboards or change non-keyboard routes.
          if (manager.IsShowingVirtualKeyboard?.Value) manager.SetVirtualKeyboardHidden();
          const oldRoute = win.LocationPathName;
          if (oldRoute === "/keyboard") queueMicrotask(() => {
            // Hidden can already have run the normal keyboard route cleanup.
            // Recheck before backing out, rather than popping another page.
            if (win.LocationPathName === oldRoute && typeof win.NavigateBack === "function")
              win.NavigateBack();
          });
          this.patch(manager, "ShowVirtualKeyboard", function (guard, original, args) {
            guard.adopt(this, args[0], args[1]);
            guard.asked(null, () => original.apply(this, args));     // a field of Steam's own handles Enter itself
          });
          this.patch(manager, "SetVirtualKeyboardVisible", function (guard) {
            guard.asked(this);
            guard.cancel();
          });
          this.patch(manager, "SetVirtualKeyboardShownInternal", function (guard, original, args) {
            if (args[0]) { guard.asked(this); return; }
            guard.hidden();
            return original.apply(this, args);
          });
          this.patch(win, "NavigateWithoutChangingFocus", function (guard, original, args) {
            if (args[0] === "/keyboard") {
              guard.asked(manager);
              guard.cancel();
              return;
            }
            // A game asks for a text through a box of Steam's: the box has to stay, the game gets the text from it
            if (args[0] === "/gameapiosk") { guard.asked(); guard.box = {win: this, seen: false}; }
            return original.apply(this, args);
          });
        }
      },
    };
    root[key] = state;
    state.timer = setInterval(() => {
      if (!state.live()) state.restore();
      else {
        try { state.scan(); }
        catch (_) { state.errors++; state.restore(); }
      }
    }, 250);
  }
  state.expires = performance.now() + Math.min(6000, Math.max(1000, request.ttlMs || 4000));
  try { state.scan(); }
  catch (_) { state.errors++; state.restore(); return {active: false, reason: "Incompatible Steam UI"}; }
  return state.status();
})
