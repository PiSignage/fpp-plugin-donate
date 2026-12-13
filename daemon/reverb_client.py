"""Receive-only Reverb connection. No donation actions are implemented."""
import asyncio
import http.client
import hashlib
import hmac
import json
import logging
import re
import ssl
from urllib.parse import urlsplit
from websockets.asyncio.client import connect

LOG = logging.getLogger(__name__)
AUTH_PATH = '/api/fpp/websocket/authorize'

class Rejected(Exception): pass
class Invalid(Exception): pass

def request(identity, path, body=None):
    server, _, token = identity
    p = urlsplit(server)
    conn = http.client.HTTPSConnection(p.hostname, p.port or 443, timeout=5, context=ssl.create_default_context())
    try:
        conn.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body),
                     {'Authorization': 'Bearer '+token, 'Accept':'application/json', 'Content-Type':'application/json'})
        r = conn.getresponse()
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
    expected = prefix+hmac.new(hashlib.sha256(identity[2].encode()).hexdigest().encode(), ('fpp-channel-v1:'+identity[1]).encode(), hashlib.sha256).hexdigest()
    if (not isinstance(host,str) or host.lower()!=urlsplit(identity[0]).hostname or
        not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',host) or type(port) is not int or not 1<=port<=65535 or
        data.get('scheme')!='wss' or not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',key) or
        data.get('controller_uuid')!=identity[1] or channel!=expected or data.get('auth_path')!=AUTH_PATH):
        raise Invalid()
    return f'wss://{host}:{port}/app/{key}?protocol=7&client=fpp-donate&version=0.7.0', key, channel

class NoRedirectConnect(connect):
    def process_redirect(self, exc):
        return exc

async def bounded(fn, *args):
    return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=12)

async def session(identity, state, verify, metric=lambda _: None):
    state('connecting')
    result = await bounded(verify, identity)
    if result=='rejected': raise Rejected()
    if result!='verified': raise ConnectionError()
    metric('authenticated')
    url,key,channel = settings(identity, await bounded(request, identity, '/api/fpp/websocket'))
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
                phase='subscribed'; state('subscribed')
            elif event=='pusher:ping': await ws.send(json.dumps({'event':'pusher:pong','data':{}}))
            elif event=='pusher:pong': pong_deadline=None
            elif event=='pusher:error': raise ConnectionError()
            # All application events intentionally ignored in this stage.

async def reconnect(identity,state,verify,metric=lambda _: None):
    delay=5
    while True:
        subscribed_at=None
        def update(value):
            nonlocal subscribed_at
            if value=='subscribed': subscribed_at=asyncio.get_running_loop().time()
            state(value)
        try: await session(identity,update,verify,metric)
        except Rejected: state('rejected'); await asyncio.sleep(60); metric('retry'); continue
        except (Invalid,ValueError,TypeError): state('invalid_response')
        except Exception: state('unavailable')
        if subscribed_at is not None and asyncio.get_running_loop().time()-subscribed_at>=60: delay=5
        await asyncio.sleep(delay); metric('retry'); delay=min(delay*2,60)

async def supervise(load,publish,stop,verify,details=None,interval=2):
    previous=None; task=None; current_state='starting'; last=None
    stats={'connected_at':None,'last_authentication':None,'reconnections':0}
    import time
    def metric(value):
        if value=='authenticated': stats['last_authentication']=int(time.time())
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
                previous=current; stats.update(connected_at=None,last_authentication=None,reconnections=0); update(current[0])
                if current[0]=='ready':
                    update('connecting'); task=asyncio.create_task(reconnect(current[1],update,verify,metric))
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
