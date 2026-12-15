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
printf '[%s] FPP Donate 0.13.0 installed; configuration preserved.\n' "$(date -Is)" >> "$LOGDIR/plugin-fpp-plugin-donate.log"
# FPP plugin hooks must have root privileges for systemd installation.
if [[ $(id -u) != 0 ]]; then
    echo 'Run this installer as root to install the service.' >&2; exit 1
fi
command -v python3 >/dev/null
# Escape systemd argument syntax; reject unusual paths rather than interpolate them.
if [[ ! "$CONFIGDIR" =~ ^/[a-zA-Z0-9_./-]+$ ]]; then
    echo 'Unsupported configuration directory path.' >&2; exit 1
fi
install -d -m 755 /opt/fpp-donate-service
python3 -m venv /opt/fpp-donate-service/venv
/opt/fpp-donate-service/venv/bin/python -m pip install --disable-pip-version-check --no-deps 'websockets==15.0.1'
install -m 644 "$PLUGIN_DIR/daemon/reverb_client.py" /opt/fpp-donate-service/reverb_client.py
install -m 644 "$PLUGIN_DIR/daemon/replay.py" /opt/fpp-donate-service/replay.py
install -m 644 "$PLUGIN_DIR/daemon/action_matcher.py" /opt/fpp-donate-service/action_matcher.py
install -m 644 "$PLUGIN_DIR/daemon/action_executor.py" /opt/fpp-donate-service/action_executor.py
install -m 644 "$PLUGIN_DIR/daemon/execution_journal.py" /opt/fpp-donate-service/execution_journal.py
install -m 644 "$PLUGIN_DIR/lib/action_commands.json" /opt/fpp-donate-service/action_commands.json
install -m 644 "$PLUGIN_DIR/daemon/service.py" /opt/fpp-donate-service/service.py
sed "s|@CONFIGDIR@|$CONFIGDIR|g" "$PLUGIN_DIR/daemon/fpp-donate.service" > /etc/systemd/system/fpp-donate.service
chmod 644 /etc/systemd/system/fpp-donate.service
systemctl daemon-reload
systemctl enable fpp-donate.service
systemctl restart fpp-donate.service
echo 'FPP Donate installation complete.' 
