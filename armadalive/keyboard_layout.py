"""The keys of the Keyboard page: which there are, where they sit and what they send.

Layout, key pages and the US character map are adapted from Thor Ergo by seekingalphacrawler (MIT, see CREDITS.md), which builds on
Armada Dual Screen Input by sa1utyeggs. Keys are sent as a US keyboard, so the session on the top screen needs a US layout."""

WIDTH, HEIGHT, GAP = 1216.0, 1040.0, 15.0     # the page stretches this to the space it has; touches use the same rectangles
HEADER, ROW = 115.0, 170.0
TOP = HEADER + GAP                            # the first row below the header
FOOTER = TOP + 3 * (ROW + GAP)
PAD_X = 752.0                                 # the trackpad starts here, beside the two lowest rows
PAGES = ("abc", "numbers", "symbols", "fn")

MODIFIERS = {"shift": 42, "ctrl": 29, "alt": 56, "super": 125, "altgr": 100}
REPEATS = frozenset((14, 111, 103, 105, 106, 108))      # Backspace, Delete and the arrows

US_MAP = {}     # character: (key code, needs Shift)
for _row, _first in (("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    for _i, _char in enumerate(_row):
        US_MAP[_char], US_MAP[_char.upper()] = (_first + _i, False), (_first + _i, True)
for _low, _high, _codes in (("1234567890-=", "!@#$%^&*()_+", range(2, 14)), ("`[]\\;',./", "~{}|:\"<>?", (41, 26, 27, 43, 39, 40, 51, 52, 53))):
    for _l, _h, _code in zip(_low, _high, _codes):
        US_MAP[_l], US_MAP[_h] = (_code, False), (_code, True)
US_MAP[" "] = (57, False)
_SHIFTED = {low: high for high, (code, shift) in US_MAP.items() if shift for low, (c, s) in US_MAP.items() if c == code and not s}


# What holding a key offers, the first one right above the finger. Only characters a US keyboard has: the others cannot be sent as keys
ALTERNATES = dict(zip("qwertyuiop", "1234567890"))
ALTERNATES.update(a="@", s="#", d="$", f="_~", g="&|", h="-_", j="+=", k="([{<", l=")]}>", z="*^", x="\"`", c="'`", v=":;", b="%", n="!", m="?/")
ALTERNATES.update({";": ":", ",": "'\";:", ".": "?!:;-_", "/": "\\|?", "@": "#&*~", "-": "_~", "+": "*^", "=": "~", "&": "|", "(": "[{<", ")": "]}>",
                   "'": "`", "\"": "`", "?": "/", "!": "|", "%": "^", "$": "~"})
CELL, POPUP = 108.0, 120.0      # width of one character in the popup, height of the popup


def shifted(char):
    """What the key types with Shift held; a character that already needs Shift stays itself."""
    return _SHIFTED.get(char, char)


PITCH = (WIDTH + GAP) / 10, ROW + GAP     # from one letter to the next, and from one row to the next


def _key(ident, label, action, value="", icon="", accent=False):
    return dict(id=ident, label=label, shifted=label, letter=False, action=action, value=value, icon=icon, accent=accent, alternates="")


def _text(char, ident=None):
    key = _key(ident or "char:" + char, char, "text", char)
    key.update(shifted=shifted(char), letter=char.isalpha(), alternates=ALTERNATES.get(char, ""))
    return key


def _raw(label, code, icon=""):
    return _key(f"key:{code}", label, "key", code, icon)


def _modifier(name, label, icon=""):
    return _key("mod:" + name, label, "modifier", name, icon)


def _page(page, label):
    return _key("page:" + page, label, "page", page)


def _place(keys, y, h, w=WIDTH, weights=None):
    weights = weights or [1.0] * len(keys)
    unit, x = (w - GAP * (len(keys) - 1)) / sum(weights), 0.0
    for key, weight in zip(keys, weights, strict=True):
        key.update(x=x, y=y, w=unit * weight, h=h)
        x += unit * weight + GAP
    return keys


def build(page="abc", pad=True):
    """Every key of a page with its rectangle. `pad` leaves the lower right corner free for the trackpad."""
    if page not in PAGES:
        raise ValueError(f"Unknown keyboard page: {page}")
    keys = _place([_key("mouse:left", "Left click", "mouse", "left"), _key("mouse:right", "Right click", "mouse", "right"),
                   _raw("Esc", 1), _raw("Tab", 15), _key("header:fn", "Fn", "fn"), _key("header:pad", "", "pad", icon="pad")],
                  0, HEADER, weights=[1.5, 1.5, 1, 1, 1, 1])
    rows = [TOP + i * (ROW + GAP) for i in range(3)]
    backspace = _raw("", 14, "backspace")
    if page == "abc":
        _extend(keys, [_text(c) for c in "qwertyuiop"], rows[0])
        _extend(keys, [_text(c) for c in "asdfghjkl;"], rows[1])
        _extend(keys, [_modifier("shift", "", "shift")] + [_text(c) for c in "zxcvbnm"] + [backspace], rows[2], weights=[1.3] + [1] * 7 + [1.8])
    elif page in ("numbers", "symbols"):
        first, second, third, other = (("1234567890", "@#$%&-+=()", "'\":;/?!", _page("symbols", "#+=")) if page == "numbers"
                                       else ("[]{}<>", "\\|_`~*^", "'\":;?!$", _page("numbers", "123")))
        _extend(keys, [_text(c) for c in first], rows[0])
        _extend(keys, [_text(c) for c in second], rows[1])
        _extend(keys, [other] + [_text(c) for c in third] + [backspace], rows[2], weights=[1.3] + [1] * 7 + [1.8])
    else:
        h = (3 * ROW - GAP) / 4
        codes = list(range(59, 69)) + [87, 88]
        function = [_raw(f"F{i + 1}", code) for i, code in enumerate(codes)]
        for i, row in enumerate((
                function[:6], function[6:],
                [_modifier("shift", "Shift"), _modifier("ctrl", "Ctrl"), _modifier("alt", "Alt"), _modifier("super", "Super"),
                 _modifier("altgr", "AltGr"), _raw("Ins", 110), _raw("Del", 111)],
                [_key("caps", "Caps", "caps"), _raw("Num", 69), _raw("Scroll", 70), _raw("Home", 102), _raw("End", 107),
                 _raw("PgUp", 104), _raw("PgDn", 109)])):
            _extend(keys, row, TOP + i * (h + GAP), h)
    w = PAD_X - GAP if pad else WIDTH
    _extend(keys, [_page("numbers", "123") if page == "abc" else _page("abc", "ABC"), _text(",", "footer:comma"),
                   _key("footer:space", "Space", "text", " "), _text(".", "footer:period")], FOOTER, w=w, weights=[1.1, 0.85, 3.1, 0.85])
    enter = _key("key:28", "Enter", "key", 28, "enter", accent=True)
    if page == "abc":
        last, weights = [_text("@", "footer:at"), _text("/", "footer:slash")], [2, 1.1, 1.1]
    else:
        last, weights = [_raw("", 105, "left"), _raw("", 103, "up"), _raw("", 108, "down"), _raw("", 106, "right")], [1.6, 1, 1, 1, 1]
    _extend(keys, [enter] + last, FOOTER + ROW + GAP, w=w, weights=weights)
    return keys


def button(name):
    """The key a controller button stands for, or None. X is ui_context and Y ui_action: InputPlumber's North and West, which it gives to Steam as X and Y."""
    return {"ui_context": _raw("", 14, "backspace"), "ui_action": _key("footer:space", "Space", "text", " "), "ui_r2": _key("key:28", "Enter", "key", 28),
            "ui_l1": _raw("", 105, "left"), "ui_r1": _raw("", 106, "right"), "ui_l2": _modifier("shift", "", "shift")}.get(name)


def _extend(keys, row, y, h=ROW, w=WIDTH, weights=None):
    keys.extend(_place(row, y, h, w, weights))


def words(keys, texts):
    """Keys for the other words a swipe may have meant, in place of the two mouse buttons."""
    if not texts:
        return []
    covered = [key for key in keys if key["action"] == "mouse"]
    new = _place([_key(f"word:{i}", text, "word", text) for i, text in enumerate(texts)], covered[0]["y"], covered[0]["h"],
                 w=covered[-1]["x"] + covered[-1]["w"])
    return new


def step(keys, key, direction, column):
    """The key next to one, for the controller. `column` is where the cursor came from, so that up and down again ends where it began."""
    if direction in ("left", "right"):
        row = sorted((k for k in keys if k["y"] == key["y"]), key=lambda k: k["x"])
        at = next(i for i, k in enumerate(row) if k["id"] == key["id"])
        return row[(at + (1 if direction == "right" else -1)) % len(row)]
    rows = {k["y"] for k in keys if (k["y"] < key["y"] if direction == "up" else k["y"] > key["y"])}
    if not rows:
        return key
    y = max(rows) if direction == "up" else min(rows)
    return min((k for k in keys if k["y"] == y), key=lambda k: max(k["x"] - column, column - k["x"] - k["w"], 0))


def popup(key):
    """Where the characters behind a key show up: in a row above it, running to the side that has room."""
    chars = key["alternates"]
    w, left = CELL * len(chars), key["x"] + key["w"] / 2 - CELL / 2
    if left + w > WIDTH:
        left, chars = left + CELL - w, chars[::-1]
    left = max(0.0, min(WIDTH - w, left))
    return dict(x=left, y=max(0.0, key["y"] - POPUP - GAP / 2), w=w, h=POPUP, chars=list(chars), selected=chars.index(key["alternates"][0]))


def in_popup(popup, key, x, y):
    """Whether a finger is still with the popup of its key: on either of them, or a good half key beside it."""
    return (min(popup["x"], key["x"]) - CELL * 0.6 <= x < max(popup["x"] + popup["w"], key["x"] + key["w"]) + CELL * 0.6
            and popup["y"] - POPUP * 0.5 <= y < key["y"] + key["h"] + ROW * 0.35)


def near(key, x, y, slop):
    return key["x"] - slop <= x < key["x"] + key["w"] + slop and key["y"] - slop <= y < key["y"] + key["h"] + slop


def hit(keys, x, y):
    """The key at a point. The gaps belong to the nearest key, so that a touch between two keys is not lost."""
    return next((key for key in keys if near(key, x, y, GAP / 2 + 0.01)), None)
