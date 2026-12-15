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

## Stage 13.7.6D+E — Optional local execution and durable action results

Existing action configuration files remain valid and execution defaults to off. To opt in, go to Content Setup → FPP Donate → Donation Actions, check **Execute matched commands on this FPP controller**, and Save Actions. Matching and demo matching must also be enabled, and the selected rule enabled. Preview Match never sends a command. Only newly authenticated, assigned, signed, unexpired demo donations accepted by the durable replay ledger can execute. Real payment events remain unsupported at this stage.

The daemon sends a single HTTP POST to loopback (127.0.0.1:80) using the named FPP command route and a JSON positional array. It does not forward tokens, accept a remote URL, follow redirects, or retry. Arguments come exclusively from the local validated action config. The four-second deadline is further limited by the event's 30-second validity; the daemon rechecks the saved action config and current local pairing immediately before sending. An in-flight command cannot be recalled.

A separate owner-only, atomic journal in private storage records a reservation **before** any command is sent. It suppresses duplicate deliveries and duplicate donation IDs for the same controller while retained, including across restart. The existing replay ledger independently guards fresh deliveries and persists receipts. A missing/corrupt/unwritable execution journal (other than a genuinely absent first-use journal) prevents execution. No retry is made on timeout, ambiguous outcome, cancellation, HTTP error, or incomplete attempt. A crash after reservation but before sending can mean a missed action; this is deliberate rather than risking a duplicate. Results record the HTTP status, not the response body or credentials. A 2xx HTTP response is not proof of playback, nor proof of command-level success for the command-specific FPP result. The page displays the latest 20 attempts and journal entries are bounded to 256 (unexpired entries are not evicted).

To upgrade manually from BC after pulling this update:

```sh
sudo install -m 644 daemon/reverb_client.py daemon/action_matcher.py daemon/action_executor.py daemon/execution_journal.py /opt/fpp-donate-service/
sudo systemctl restart fpp-donate.service
```

The existing catalog installed in BC is unchanged. The usual installer copies the new modules. The Laravel receipt still confirms receipt of a donation event, not execution; no Laravel changes are required.

```sh
php tests/action_execution.php
/opt/fpp-donate-service/venv/bin/python -B tests/action_execution.py
node tests/action_payload.js # optional on a development machine
```

The local POST route is documented in FPP's source (src/fpp.cpp) and its OpenAPI explorer (Help → REST API).

## Stage 13.7.7+8 — Central execution reporting

Deploy the matching Laravel migration and authenticated POST endpoint (/api/fpp/donations/execution) before upgrading the FPP controller.

- A new, signed and replay-protected demo donation reserves its local action attempt and report metadata in the same atomic private journal write, before any FPP command is sent. A bounded background worker reports the reservation or final outcome independently of receipt acknowledgements.
- Only report transmissions are retried. The local command is never retried. Reports are accepted for 24 hours after the original 30-second event expiry; a report never extends the validity of the command.
- Temporary failures retain the queued result across process restart. Laravel acknowledgements are idempotent. An acknowledgement of an earlier attempt state cannot discard a newer result. Rejected reports (HTTP 403, 409, 422) are not endlessly retried.
- Reports are bound to the original event, delivery, controller, channel and credential scope. Re-pairing does not send old reports using a different token.
- Local journal capacity remains 256 attempts. Eligible old entries can be evicted; unreported results for the current pairing are retained until the report deadline, so a full outbox can safely prevent additional actions rather than discard pending results.
- Older DE history remains readable, but those records are not backfilled because they lack report metadata. Dry runs and unmatched donations do not create action attempts or reports. The local page shows report status. Laravel's Recent donation deliveries displays action outcome and report time separately from receipt status.
- A successful HTTP command response is not confirmation of playback, and an incomplete/unknown attempt is never rerun.

Manual service update after pulling:

```sh
sudo install -m 644 daemon/reverb_client.py daemon/action_executor.py daemon/execution_journal.py /opt/fpp-donate-service/
sudo systemctl restart fpp-donate.service
```

No new dependencies. Run `php tests/execution_reporting.php` and `/opt/fpp-donate-service/venv/bin/python -B tests/execution_reporting.py` in addition to previous tests.
