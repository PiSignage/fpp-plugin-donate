#!/bin/bash
set -e
PLUGIN_DIR="$(cd -- "$(dirname -- "$0")/.." && pwd)"
: "${FPPDIR:=/opt/fpp}"
if [[ -r "$FPPDIR/scripts/common" ]]; then
    . "$FPPDIR/scripts/common"
fi
CONFIGDIR="$(getSetting configDirectory 2>/dev/null || true)"
CONFIGDIR="${CONFIGDIR:-/home/fpp/media/config}"
LOGDIR="$(getSetting logDirectory 2>/dev/null || true)"
LOGDIR="${LOGDIR:-/home/fpp/media/logs}"
CONFIG="$CONFIGDIR/plugin.fpp-plugin-donate.json"
mkdir -p "$CONFIGDIR" "$LOGDIR"
if [[ -L "$CONFIG" || ( -e "$CONFIG" && ! -f "$CONFIG" ) ]]; then
    echo 'Unsafe configuration path' >&2; exit 1
fi
if [[ ! -e "$CONFIG" ]]; then
    (umask 077; set -o noclobber; cat "$PLUGIN_DIR/config/fpp-plugin-donate.json.example" > "$CONFIG")
    if [[ $(id -u) == 0 ]]; then chown fpp:fpp "$CONFIG"; fi
fi
PRIVATE="$CONFIGDIR/fpp-plugin-donate-private"
if [[ -L "$PRIVATE" || ( -e "$PRIVATE" && ! -d "$PRIVATE" ) ]]; then
    echo 'Unsafe private directory' >&2; exit 1
fi
mkdir -p -m 700 "$PRIVATE"
chmod 700 "$PRIVATE"
chmod 600 "$CONFIG"
if [[ $(id -u) == 0 ]]; then chown fpp:fpp "$PRIVATE" "$CONFIG"; fi
printf '[%s] FPP Donate 0.3.0 installed; configuration preserved.\n' "$(date -Is)" >> "$LOGDIR/plugin-fpp-plugin-donate.log"
echo 'FPP Donate installation complete.'
