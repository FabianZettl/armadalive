#!/bin/sh
# Routes the device's ArmadaLive key to ArmadaLive. Run once with sudo.
#
# AYN Thor: the AYN button (KEY_F24). InputPlumber maps it to a gamepad button the emulated controller does not have, so
# by default it does nothing.
# AYANEO Pocket DS: there is no spare key, so the key with the share-like icon (BTN2) is used. InputPlumber maps it to
# the L5 back button, which Steam's default layouts leave unbound.
# This installs a copy of the device's InputPlumber capability map that sends that key to InputPlumber's D-Bus device as
# ui_quick2 instead; ArmadaLive listens for that event and brings its window to the front.
#
# Adapted from ThorHUD's ayn-button.sh (MIT, Copyright (c) 2026 Mike Klein, https://github.com/mtklein/thorhud): the same
# override serves both apps, so running either script once is enough. See CREDITS.md for the license text.
#
#   sudo ./ayn-button.sh           install the override
#   sudo ./ayn-button.sh --remove  go back to InputPlumber's own map
#   ./ayn-button.sh --path         print where this device's override goes
#   ./ayn-button.sh --print        print the override this device should have, without installing it
#
# The override lives in /etc, which belongs to the current OS deployment: after a rollback, run it again.
set -eu
share=${ARMADALIVE_INPUTPLUMBER_SHARE:-/usr/share/inputplumber}
etc=${ARMADALIVE_INPUTPLUMBER_ETC:-/etc/inputplumber}
compatible=$(tr '\0' '\n' < "${ARMADALIVE_DT_COMPATIBLE:-/sys/firmware/devicetree/base/compatible}" 2>/dev/null || true)

case "$compatible" in
    *ayaneo,pocketds*) map=ayaneo_type10 entry="Share looking icon to LeftPaddle2" button=LeftPaddle2 key="share icon key" ;;
    *)                 map=ayn_type2     entry="AYN Key"                           button=QuickAccess2 key="AYN key" ;;
esac
src=$share/capability_maps/$map.yaml
dst=$etc/capability_maps.d/$map.yaml

check_source() {
    grep -q "button: $button" "$src" || { echo "unexpected $src; not changing anything" >&2; exit 1; }
}

expected() {
    check_source
    echo "# Installed by ArmadaLive's ayn-button.sh: the $key goes to InputPlumber's D-Bus device (ui_quick2)."
    sed "/name: $entry/,/button: $button/{s/^      gamepad:\$/      dbus: ui_quick2/;/button: $button/d;}" "$src"
}

case "${1:-}" in
    --path) echo "$dst"; exit 0 ;;
    --print) expected; exit 0 ;;
esac

# Tests point ARMADALIVE_INPUTPLUMBER_ETC at a scratch folder, which needs no root.
[ -n "${ARMADALIVE_INPUTPLUMBER_ETC:-}" ] || [ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }

if [ "${1:-}" = --remove ]; then
    rm -f "$dst"
else
    check_source
    mkdir -p "$(dirname "$dst")"
    expected >"$dst.new"
    mv "$dst.new" "$dst"
fi
[ -n "${ARMADALIVE_NO_RELOAD:-}" ] || systemctl restart inputplumber
echo "done"
