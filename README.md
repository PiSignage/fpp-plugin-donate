# FPP Donate — 0.5.0
FPP 10.2 development plugin. Install/update via FPP Plugin Manager. Content Setup > FPP Donate. Enable FPP admin authentication and verify config/private files cannot be downloaded before pairing. PHP cURL required. HTTPS only, trusted certificates required, no redirects. Pairing and Test Connection are explicit administrator actions. The systemd daemon verifies identity every 60 seconds when enabled and paired; no WebSocket yet. Disabled or revoked remote controllers both reject authentication. Credentials retained on failure and uninstall. If remote pairing succeeds but response or local storage fails, revoke in Laravel before retrying. Local unpairing requires explicit confirmation and removes only local credentials. Revoke the old credentials in Laravel before pairing again. Invalid credential files can be removed using the recovery form; unsafe paths require manual administrator repair. Run php tests/recovery.php. Do not share configuration backups. Run php tests/storage.php and php tests/api.php. License not selected.

Service: fpp-donate.service, runs as fpp. Root installation required. Status: systemctl status fpp-donate; logs: journalctl -u fpp-donate. Journal retention follows system policy; transition logging is rate limited. Refresh admin page for status. Run python3 tests/lifecycle.py. Uninstall preserves credentials.

## v0.8.0
Receive-only WSS connection, same hostname as paired HTTPS origin. Requires python3-venv and PyPI access during installation. Local plaintext WS is intentionally unsupported. No donation events processed. Authentication rechecked every 60 seconds; local settings polled every 2 seconds.

## v0.8.0
Requires credential-scoped channel discovery on Laravel. Live status polls the existing administration page; no new public status endpoint. Retry count resets when configuration changes or daemon restarts. No application events are processed.

Synthetic test events are validated, signed, expire after 30 seconds and never trigger playback. Replay cache is in memory.
