"""Export the app's colours as a Decky CSS Loader theme, so Steam's screen takes the accent of this one (the reverse of palette.SteamAccent)."""
import json, os, re

THEMES = os.path.expanduser("~/homebrew/themes")
NAME = "ArmadaLive"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
# --gpColor-Blue is Steam's accent (what palette.SteamAccent reads); the others are only for themes that want them
KEYS = {"accent": "--gpColor-Blue", "bg": "--armadalive-bg", "card": "--armadalive-card", "text": "--armadalive-text"}


def write(colors, root=THEMES):
    """colors: {"accent": "#rrggbb", ...}. Writes <root>/ArmadaLive/{theme.json,shared.css}; returns the folder, "" if a colour is unusable."""
    if not all(isinstance(colors.get(k), str) and _HEX.match(colors[k]) for k in KEYS):
        return ""
    folder = os.path.join(root, NAME)
    os.makedirs(folder, exist_ok=True)
    css = ":root {\n" + "".join(f"  {KEYS[k]}: {colors[k]};\n" for k in KEYS) + "}\n"
    theme = {"name": NAME, "author": "ArmadaLive", "version": "v1.0", "manifest_version": 8, "target": "System-Wide",
             "description": "Colours of the ArmadaLive theme in use, written by ArmadaLive.",
             "inject": {"shared.css": ["SP", "QuickAccess.*", "MainMenu.*"]}}
    for name, text in (("shared.css", css), ("theme.json", json.dumps(theme, indent=2) + "\n")):
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)
    return folder
