#!/bin/bash
set -e
if [[ $(id -u) != 0 ]]; then echo 'Run as root to remove service.' >&2; exit 1; fi
if [[ -f /etc/systemd/system/fpp-donate.service ]]; then
    systemctl disable --now fpp-donate.service
    rm /etc/systemd/system/fpp-donate.service
    systemctl daemon-reload
fi
rm -f /opt/fpp-donate-service/service.py
rmdir /opt/fpp-donate-service 2>/dev/null || true
echo 'FPP Donate removed. Persistent configuration and logs retained.'
