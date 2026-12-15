"""Receive-only Reverb connection. Donation action execution is optional and local."""
import asyncio
import http.client
import hashlib
import hmac
import json
import logging
import re
import random
import ssl
import time
import uuid
from urllib.parse import urlsplit
from websockets.asyncio.client import connect

LOG = logging.getLogger(__name__)
PLUGIN_VERSION = '0.13.0'
HEARTBEAT_PATH = '/api/fpp/controller/heartbeat'
RECEIPT_PATH = '/api/fpp/donations/receipt'
EXECUTION_PATH = '/api/fpp/donations/execution'
AUTH_PATH = '/api/fpp/websocket/authorize'

class Rejected(Exception): pass
class Invalid(Exception): pass
class ReportRejected(Exception): pass

def request(identity, path, body=None):
    server, _, token = identity
    p = urlsplit(server)
    conn = http.client.HTTPSConnection(p.hostname, p.port or 443, timeout=5, context=ssl.create_default_context())
    try:
        conn.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body),
                     {'Authorization': 'Bearer '+token, 'Accept':'application/json', 'Content-Type':'application/json'})
        r = conn.getresponse()
        if path == RECEIPT_PATH and r.status in (403,409,422): raise Invalid()
        if path == EXECUTION_PATH and r.status in (403,409,422): raise ReportRejected()
        if r.status in (401,403): raise Rejected()
        if r.status != 200: raise ConnectionError()
        raw = r.read(65537)
        if len(raw)>65536: raise Invalid()
        data = json.loads(raw)
        if not isinstance(data, dict): raise Invalid()
        return data
    finally: conn.close()

def settings(identity, data):
    host = data.get('host')
    key = data.get('key')
    port = data.get('port')
    channel = data.get('channel')
    prefix = 'private-fpp.controller.'+identity[1]+'.'
    match = re.fullmatch(re.escape(prefix)+r'([a-f0-9]{32})\.([a-f0-9]{64})', channel or '') if isinstance(channel,str) else None
    generation = match.group(1) if match else ''
    expected = prefix+generation+'.'+hmac.new(hashlib.sha256(identity[2].encode()).hexdigest().encode(), ('fpp-channel-v2:'+identity[1]+':'+generation).encode(), hashlib.sha256).hexdigest()
    if (not isinstance(host,str) or host.lower()!=urlsplit(identity[0]).hostname or
        not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',host) or type(port) is not int or not 1<=port<=65535 or
        data.get('scheme')!='wss' or not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',key) or
        data.get('controller_uuid')!=identity[1] or channel!=expected or data.get('auth_path')!=AUTH_PATH):
        raise Invalid()
    return f'wss://{host}:{port}/app/{key}?protocol=7&client=fpp-donate&version={PLUGIN_VERSION}', key, channel

def accept_test(identity, channel, data, seen, now):
    if not isinstance(data,dict) or set(data)!= {'event_id','controller_uuid','issued_at','expires_at','test','signature'}: return False
    event_id=data['event_id']; issued=data['issued_at']; expires=data['expires_at']
    if not isinstance(event_id,str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',event_id): return False
    if data['controller_uuid']!=identity[1] or data['test'] is not True or type(issued) is not int or type(expires) is not int or expires-issued!=30 or not issued-5<=now<expires: return False
    signature=data['signature']
    expected=hmac.new(hashlib.sha256(identity[2].encode()).hexdigest().encode(),f'fpp-test-v1:{channel}:{event_id}:{issued}:{expires}'.encode(),hashlib.sha256).hexdigest()
    if not isinstance(signature,str) or not re.fullmatch(r'[a-f0-9]{64}',signature) or not hmac.compare_digest(signature,expected): return False
    if hasattr(seen, "claim"):
        return seen.claim(event_id, expires, now)
    for key in list(seen):
        if seen[key]<=now: del seen[key]
    if event_id in seen or len(seen)>=4096: return False
    seen[event_id]=expires
    return True

def accept_donation(identity, channel, data, seen, now):
    fields = ('event_id','delivery_id','controller_uuid','organization_uuid','donation_uuid','station_uuid',
              'issued_at','expires_at','amount_minor','currency','provider','demo')
    if not isinstance(data, dict) or set(data) != set(fields) | {'signature'}: return False
    for field in fields[:6]:
        if not isinstance(data[field], str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', data[field]): return False
    issued, expires, amount = (data[k] for k in fields[6:9])
    if data['controller_uuid'] != identity[1] or any(type(v) is not int for v in (issued,expires,amount)): return False
    if expires-issued != 30 or not issued-5 <= now < expires or not 1 <= amount <= 4294967295: return False
    if not isinstance(data['currency'],str) or not re.fullmatch(r'[A-Z]{3}',data['currency']): return False
    if data['provider'] != 'demo' or data['demo'] is not True: return False
    message = ':'.join(['fpp-donation-v1',channel]+[str(data[k]) if k != 'demo' else '1' for k in fields])
    expected = hmac.new(hashlib.sha256(identity[2].encode()).hexdigest().encode(),message.encode(),hashlib.sha256).hexdigest()
    signature = data['signature']
    if not isinstance(signature,str) or not re.fullmatch(r'[a-f0-9]{64}',signature) or not hmac.compare_digest(signature,expected): return False
    event_id = data['delivery_id']
    if hasattr(seen,'claim'): return seen.claim(event_id,expires,now, {'event_id':data['event_id'],'delivery_id':event_id,'channel':channel})
    for key in list(seen):
        if seen[key] <= now: del seen[key]
    if event_id in seen or len(seen)>=4096: return False
    seen[event_id]=expires
    return True

class NoRedirectConnect(connect):
    def process_redirect(self, exc):
        return exc

async def bounded(fn, *args):
    return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=12)

async def heartbeat(identity, channel, subscribed, retries):
    """One serial reporter per connection attempt; never logs credentials or channel."""
    while True:
        ready = subscribed.is_set()
        body = {'state': 'subscribed' if ready else 'connecting',
                'plugin_version': PLUGIN_VERSION, 'reconnections': min(retries(), 2147483647)}
        if ready: body['channel'] = channel
        try:
            response = await bounded(request, identity, HEARTBEAT_PATH, body)
            if response.get('accepted') is not True: raise Invalid()
        except Rejected:
            raise
        except Exception:
            LOG.debug('Controller heartbeat unavailable; will retry')
        if ready:
            await asyncio.sleep(random.uniform(55, 65))
        else:
            try: await asyncio.wait_for(subscribed.wait(), timeout=random.uniform(55, 65))
            except TimeoutError: pass

async def receipts(identity, pending):
    while True:
        now = time.time()
        for key, (body, deadline) in list(pending.items()):
            if now >= deadline:
                pending.pop(key, None); LOG.warning('Donation receipt expired: %s', key); continue
            try:
                result = await bounded(request, identity, RECEIPT_PATH, body)
                if result.get('accepted') is not True: raise Invalid()
            except Rejected:
                raise
            except Invalid:
                pending.pop(key, None); LOG.warning('Donation receipt rejected: %s', key)
            except Exception:
                LOG.debug('Donation receipt unavailable; will retry: %s', key)
            else:
                pending.pop(key, None); LOG.info('Donation receipt acknowledged: %s', key)
        await asyncio.sleep(2)

async def session(identity, state, verify, metric=lambda _: None, seen=None, retries=None, pending=None):
    if seen is None: seen={}
    if pending is None: pending={}
    state('connecting')
    result = await bounded(verify, identity)
    if result=='rejected': raise Rejected()
    if result!='verified': raise ConnectionError()
    metric('authenticated')
    url,key,channel = settings(identity, await bounded(request, identity, '/api/fpp/websocket'))
    subscribed = asyncio.Event()
    async def receive():
        async with NoRedirectConnect(url, ssl=ssl.create_default_context(), proxy=None, open_timeout=10,
                                     close_timeout=2, ping_interval=20,ping_timeout=20,max_size=65536,max_queue=8) as ws:
            loop=asyncio.get_running_loop()
            phase='handshake'; deadline=loop.time()+15; next_verify=loop.time()+60
            pong_deadline=None; last_rx=loop.time()
            while True:
                now=loop.time()
                if phase!='subscribed' and now>=deadline: raise ConnectionError()
                if pong_deadline is not None and now>=pong_deadline: raise ConnectionError()
                if now>=next_verify:
                    result=await bounded(verify,identity)
                    if result=='rejected': raise Rejected()
                    if result!='verified': raise ConnectionError()
                    fresh=settings(identity,await bounded(request,identity,'/api/fpp/websocket'))
                    if fresh!=(url,key,channel): raise ConnectionError()
                    metric('authenticated')
                    next_verify=loop.time()+60
                try: raw=await asyncio.wait_for(ws.recv(),timeout=1)
                except TimeoutError:
                    if phase=='subscribed' and pong_deadline is None and loop.time()-last_rx>=30:
                        await ws.send(json.dumps({'event':'pusher:ping','data':{}})); pong_deadline=loop.time()+10
                    continue
                last_rx=loop.time()
                msg=json.loads(raw)
                if not isinstance(msg,dict): raise Invalid()
                event=msg.get('event'); data=msg.get('data',{})
                if isinstance(data,str): data=json.loads(data) if data else {}
                if event=='pusher:connection_established':
                    if phase!='handshake' or not isinstance(data,dict): raise Invalid()
                    socket=data.get('socket_id')
                    if not isinstance(socket,str) or not re.fullmatch(r'[0-9]{1,20}\.[0-9]{1,20}',socket): raise Invalid()
                    auth=(await bounded(request,identity,AUTH_PATH,{'socket_id':socket,'channel_name':channel})).get('auth')
                    if not isinstance(auth,str) or not re.fullmatch(re.escape(key)+r':[a-f0-9]{64}',auth): raise Invalid()
                    await ws.send(json.dumps({'event':'pusher:subscribe','data':{'channel':channel,'auth':auth}}))
                    phase='subscription'; deadline=loop.time()+15
                elif event=='pusher_internal:subscription_succeeded':
                    if phase!='subscription' or msg.get('channel')!=channel: raise Invalid()
                    phase='subscribed'; state('subscribed'); subscribed.set()
                elif event=='pusher:ping': await ws.send(json.dumps({'event':'pusher:pong','data':{}}))
                elif event=='pusher:pong': pong_deadline=None
                elif event=='pusher:error': raise ConnectionError()
                elif event=='fpp.synthetic.test' and phase=='subscribed' and msg.get('channel')==channel:
                    try:
                        accepted = accept_test(identity,channel,data,seen,int(time.time()))
                    except (OSError, ValueError, TypeError):
                        LOG.warning('Replay storage unavailable; synthetic event rejected')
                        raise ConnectionError() from None
                    if accepted:
                        LOG.info('Synthetic test event received: %s',data['event_id'])
                        metric('test_received')
                elif event=='donation.completed' and phase=='subscribed' and msg.get('channel')==channel:
                    try:
                        accepted = accept_donation(identity,channel,data,seen,int(time.time()))
                    except (OSError, ValueError, TypeError):
                        LOG.warning('Replay storage unavailable; donation event rejected')
                        raise ConnectionError() from None
                    if accepted:
                        LOG.info('Demo donation event received: %s',data['delivery_id'])
                        if hasattr(seen, 'claim'):
                            # Receipt and replay claim already persisted atomically.
                            # Read local settings only after a newly accepted donation.
                            try:
                                from action_executor import process_donation
                                await process_donation(seen.directory, data, identity, channel)
                            except Exception:
                                LOG.warning('Donation action match unavailable; receipt preserved')
                        elif len(pending) < 4096:
                            pending[data['delivery_id']] = ({'event_id':data['event_id'],'delivery_id':data['delivery_id'],'channel':channel},data['expires_at']+120)
                        else:
                            LOG.warning('Donation receipt queue full')
                # All other application events ignored.
    if retries is None:
        await receive()
        return
    receiver = asyncio.create_task(receive())
    reporter = asyncio.create_task(heartbeat(identity, channel, subscribed, retries))
    acknowledger = None if hasattr(pending, "claim") else asyncio.create_task(receipts(identity, pending))
    tasks = tuple(t for t in (receiver, reporter, acknowledger) if t is not None)
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        # Prioritize authentication rejection if both tasks finish together.
        if reporter in done: await reporter
        if acknowledger in done: await acknowledger
        if receiver in done: await receiver
    finally:
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

async def durable_receipts(identity, ledger):
    while True:
        try:
            await receipts(identity, ledger)
        except Rejected:
            await asyncio.sleep(60)
        except (OSError, ValueError, TypeError):
            LOG.warning('Donation receipt storage unavailable; will retry')
            await asyncio.sleep(5)

async def execution_reports(identity,journal,scope):
    """Retry delivery of results only; this worker has no local command transport."""
    delay=5
    while True:
        try:
            pending=journal.pending_reports(scope,int(time.time()))
            for body in pending:
                # Do not submit an expired or changed snapshot selected before a long network stall.
                fresh=journal.pending_reports(scope,int(time.time()))
                if body not in fresh:
                    continue
                try:
                    result=await bounded(request,identity,EXECUTION_PATH,body)
                    if result.get('accepted') is not True:
                        raise Invalid()
                except ReportRejected:
                    journal.acknowledge_report(scope,body['delivery_id'],body['state'],False)
                    LOG.warning('Donation action report rejected: %s (%s)',body['delivery_id'],body['state'])
                else:
                    journal.acknowledge_report(scope,body['delivery_id'],body['state'],True)
                    LOG.info('Donation action report acknowledged: %s (%s)',body['delivery_id'],body['state'])
            delay=5
            await asyncio.sleep(3)
        except Rejected:
            await asyncio.sleep(60)
        except (OSError,ValueError,TypeError,KeyError,RecursionError,TimeoutError,Invalid,http.client.HTTPException):
            LOG.debug('Donation action report unavailable; will retry')
            await asyncio.sleep(delay)
            delay=min(delay*2,60)

async def reconnect(identity,state,verify,metric=lambda _: None, ledger=None):
    if ledger is None:
        await reconnect_loop(identity,state,verify,metric,ledger)
        return
    from execution_journal import ExecutionJournal
    worker = asyncio.create_task(durable_receipts(identity, ledger))
    reporter = asyncio.create_task(execution_reports(identity,ExecutionJournal(ledger.directory),ledger.scope))
    try:
        await reconnect_loop(identity,state,verify,metric,ledger)
    finally:
        worker.cancel()
        reporter.cancel()
        await asyncio.gather(worker,reporter,return_exceptions=True)

async def reconnect_loop(identity,state,verify,metric=lambda _: None, ledger=None):
    delay=5
    retries=0
    seen=ledger if ledger is not None else {}
    pending=ledger if ledger is not None else {}
    while True:
        subscribed_at=None
        def update(value):
            nonlocal subscribed_at
            if value=='subscribed': subscribed_at=asyncio.get_running_loop().time()
            state(value)
        try: await session(identity,update,verify,metric,seen,lambda: retries,pending)
        except Rejected: state('rejected'); await asyncio.sleep(60); retries+=1; metric('retry'); continue
        except (Invalid,ValueError,TypeError): state('invalid_response')
        except Exception: state('unavailable')
        if subscribed_at is not None and asyncio.get_running_loop().time()-subscribed_at>=60: delay=5
        await asyncio.sleep(delay); retries+=1; metric('retry'); delay=min(delay*2,60)

async def supervise(load,publish,stop,verify,details=None,interval=2,replay_directory=None):
    previous=None; task=None; current_state='starting'; last=None
    stats={'connected_at':None,'last_authentication':None,'reconnections':0}
    import time
    def metric(value):
        if value=='authenticated': stats['last_authentication']=int(time.time())
        elif value=='test_received': stats['last_test_event']=int(time.time())
        elif value=='retry': stats['reconnections']+=1
    def update(value):
        nonlocal current_state
        current_state=value
        stats['connected_at']=int(time.time()) if value=='subscribed' else None
    def emit(value):
        if details is None: publish(value)
        else: details(value,dict(stats))
    try:
        while not stop.is_set():
            try: current=load()
            except (OSError,ValueError,TypeError,KeyError): current=('storage_error',None)
            if current!=previous:
                if task:
                    task.cancel(); await asyncio.gather(task,return_exceptions=True); task=None
                previous=current; stats.pop('last_test_event',None); stats.update(connected_at=None,last_authentication=None,reconnections=0); update(current[0])
                if current[0]=='ready':
                    update('connecting')
                    if replay_directory is None:
                        task=asyncio.create_task(reconnect(current[1],update,verify,metric))
                    else:
                        from replay import ReplayLedger
                        task=asyncio.create_task(reconnect(current[1],update,verify,metric,ReplayLedger(replay_directory,current[1])))
            if current_state!=last:
                LOG.info('Controller state: %s',current_state); last=current_state
            if task and task.done():
                await asyncio.gather(task,return_exceptions=True); task=None; previous=None; update('unavailable')
            emit(current_state)
            await asyncio.sleep(interval)
    finally:
        if task:
            task.cancel(); await asyncio.gather(task,return_exceptions=True)
        update('stopped'); emit('stopped')
