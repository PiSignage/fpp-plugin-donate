"""Execute one approved local command after an authenticated durable replay claim."""
import asyncio
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import quote

import action_matcher as matcher
from execution_journal import ExecutionJournal, scope_for
from service import snapshot

LOG=logging.getLogger(__name__)
HOST='127.0.0.1'
PORT=80
TIMEOUT=4.0

async def send_command(action,expires_at,still_enabled):
    """Fixed loopback POST; no redirects, retries, bearer tokens or remote URLs.

    Only HTTP status is recorded: FPP command result bodies vary by command.
    A 2xx response is not proof that a sequence actually played.
    """
    writer=None
    remaining=expires_at-time.time()
    if remaining<=0:
        return 'expired',None
    # Command + args are from the strictly validated local catalog configuration.
    payload=json.dumps(action['args'],ensure_ascii=True,separators=(',',':')).encode('ascii')
    path='/api/command/'+quote(action['command'],safe='')
    request=(f'POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n'
             f'Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n').encode('ascii')+payload
    try:
        async with asyncio.timeout(min(TIMEOUT,remaining)):
            reader,writer=await asyncio.open_connection(HOST,PORT,limit=16384)
            # Settings may have changed while opening the socket.
            if not still_enabled():
                return 'config_changed',None
            if time.time()>=expires_at:
                return 'expired',None
            writer.write(request)
            await writer.drain()
            headers=await reader.readuntil(b'\r\n\r\n')
            status_line=headers.split(b'\r\n',1)[0]
            m=re.fullmatch(rb'HTTP/1\.[01] ([0-9]{3})(?: [^\r\n]*)?',status_line)
            if not m:
                return 'unknown',None
            status=int(m.group(1))
            if 200<=status<=299:
                return 'http_success',status
            if 300<=status<=599:
                return 'http_error',status
            return 'unknown',None
    except (OSError,TimeoutError,asyncio.IncompleteReadError,asyncio.LimitOverrunError):
        return 'unknown',None
    finally:
        if writer is not None:
            writer.close()

async def process_donation(directory,event,identity,channel=None):
    """Only called by the receiver after signature/assigned-controller/replay checks."""
    delivery=event['delivery_id']
    # Stage BC semantics and configuration migration preserve existing dry-run behavior.
    try:
        config=matcher.load(directory)
    except (OSError,ValueError,KeyError,TypeError,RecursionError):
        matcher.dry_run(directory,event)
        return
    if not config.get('execute_enabled',False):
        matcher.dry_run(directory,event)
        return
    if event['demo'] is not True or event['provider']!='demo' or event['controller_uuid']!=identity[1]:
        return
    action=matcher.match(config,event['amount_minor'],event['currency'],True)
    if not action:
        LOG.info('Donation action: no match (%s)',delivery)
        return
    now=int(time.time())
    if not event['issued_at']-5<=now<event['expires_at']:
        LOG.info('Donation action expired before execution: %s',delivery)
        return
    journal=ExecutionJournal(directory)
    # Do not start if durable storage is unavailable. Replay receipt remains independent.
    try:
        report=None if channel is None else {'scope':scope_for(identity),'event_id':event['event_id'],'channel':channel,
                                               'ack_state':None,'ack_result':None}
        reserved=journal.reserve(event,action,now,report)
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        LOG.warning('Donation action journal unavailable; execution skipped (%s)',delivery)
        return
    if not reserved:
        LOG.info('Duplicate donation action suppressed: %s',delivery)
        return

    def still_enabled():
        try:
            return (int(time.time())>=now and snapshot(Path(directory).parent)==('ready',identity)
                    and matcher.load(directory)==config)
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            return False

    state,status='unknown',None
    try:
        state,status=await send_command(action,event['expires_at'],still_enabled)
    finally:
        # Even cancellation or a crash must not turn an ambiguous attempt into a retry.
        try:
            journal.finish(delivery,state,status,int(time.time()))
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            LOG.warning('Donation action result not persisted; do not retry (%s)',delivery)
        LOG.info('Donation action result: %s (HTTP %s), action %s (%s), delivery %s',
                 state,status if status is not None else '-',action['id'],action['command'],delivery)
