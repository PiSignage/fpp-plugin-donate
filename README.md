# FPP Donate — 0.5.0
FPP 10.2 development plugin. Install/update via FPP Plugin Manager. Content Setup > FPP Donate. Enable FPP admin authentication and verify config/private files cannot be downloaded before pairing. PHP cURL required. HTTPS only, trusted certificates required, no redirects. Pairing and Test Connection are explicit administrator actions. The systemd daemon verifies identity every 60 seconds when enabled and paired; no WebSocket yet. Disabled or revoked remote controllers both reject authentication. Credentials retained on failure and uninstall. If remote pairing succeeds but response or local storage fails, revoke in Laravel before retrying. Local unpairing requires explicit confirmation and removes only local credentials. Revoke the old credentials in Laravel before pairing again. Invalid credential files can be removed using the recovery form; unsafe paths require manual administrator repair. Run php tests/recovery.php. Do not share configuration backups. Run php tests/storage.php and php tests/api.php. License not selected.

Service: fpp-donate.service, runs as fpp. Root installation required. Status: systemctl status fpp-donate; logs: journalctl -u fpp-donate. Journal retention follows system policy; transition logging is rate limited. Refresh admin page for status. Run python3 tests/lifecycle.py. Uninstall preserves credentials.

## v0.8.0
Receive-only WSS connection, same hostname as paired HTTPS origin. Requires python3-venv and PyPI access during installation. Local plaintext WS is intentionally unsupported. No donation events processed. Authentication rechecked every 60 seconds; local settings polled every 2 seconds.

## v0.8.0
Requires credential-scoped channel discovery on Laravel. Live status polls the existing administration page; no new public status endpoint. Retry count resets when configuration changes or daemon restarts. No application events are processed.

Synthetic test events are validated, signed, expire after 30 seconds and never trigger playback. Replay cache is in memory.

## Stage 13.7.6B+C — Local donation action editor and matching (dry run)

The Donate page now has a **Donation Actions** card. This stage never invokes FPP commands. It supports local display/playlist/effect/preset commands selected from the command schema supplied by FPPTEST, plus the SLED donation trigger and Play Media. The editor checks the controller's command list, marks unavailable commands, and attempts to get local suggestions for fields such as playlists and presets. If suggestions are unavailable, enter the exact local name. The server rejects invalid command names and malformed positional arguments. System, arbitrary URL, script and nested commands are not included. A configured preset can contain other FPP commands; verify the preset before enabling execution in a future stage.

- Enable matching and demo matching separately. Both default to off.
- Amounts are integer minor units (e.g. GBP 100 = £1). Maximum is inclusive or blank for no limit. Currency must match exactly.
- The enabled matching rule with the highest priority wins; first listed wins ties. Move up/down to change tie order.
- Preview uses the draft, not the saved configuration; no command or donation is created. Save Actions is required to persist.
- A newly accepted, signed, unexpired, replay-protected demo donation uses the current local configuration. Journal entries report a dry-run match (action ID and command, not arguments), no match, or invalid configuration. Duplicate events never match again. The existing durable receipt is independent.
- Real donation events remain unsupported by the existing event receiver; the preview can simulate a non-demo amount for later functionality.

The existing installer and upgrade hook install the new matcher and catalog. For manual deployment after pulling the repository, install the changed service files with:

```sh
sudo install -m 644 daemon/reverb_client.py /opt/fpp-donate-service/reverb_client.py
sudo install -m 644 daemon/action_matcher.py /opt/fpp-donate-service/action_matcher.py
sudo install -m 644 lib/action_commands.json /opt/fpp-donate-service/action_commands.json
sudo systemctl restart fpp-donate.service
```

Run the existing plugin tests and the additions:

```sh
php tests/action_rules.php
/opt/fpp-donate-service/venv/bin/python -B tests/action_matching.py
# Optional on a development machine with Node.js:
node tests/action_payload.js
```

No Laravel changes or database migrations are needed for this batch.
