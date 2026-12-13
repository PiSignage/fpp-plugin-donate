import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
import reverb_client as r
I=('https://example.org','12345678-1234-1234-1234-123456789abc','a'*64)
G='0'*32
C='private-fpp.controller.'+I[1]+'.'+G+'.'+r.hmac.new(r.hashlib.sha256(I[2].encode()).hexdigest().encode(), ('fpp-channel-v2:'+I[1]+':'+G).encode(),r.hashlib.sha256).hexdigest()
D=dict(host='example.org',port=443,scheme='wss',key='key',controller_uuid=I[1],channel=C,auth_path=r.AUTH_PATH)
class Settings(unittest.TestCase):
    def test_valid(self): self.assertTrue(r.settings(I,D)[0].startswith('wss://example.org:443/'))
    def test_invalid_fields(self):
        for k,v in dict(host='evil.org',port=True,scheme='ws',key='a/b',controller_uuid='other',channel='other',auth_path='https://evil.org').items():
            with self.subTest(k=k),self.assertRaises(r.Invalid): r.settings(I,D|{k:v})
    def test_redirect(self):
        e=ValueError(); self.assertIs(r.NoRedirectConnect.process_redirect(None,e),e)
class Fake:
    def __init__(self,frames): self.frames=iter(frames); self.sent=[]
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def recv(self):
        try: return json.dumps(next(self.frames))
        except StopIteration: raise ConnectionError()
    async def send(self,s): self.sent.append(json.loads(s))
class Session(unittest.IsolatedAsyncioTestCase):
    async def run_frames(self,frames,auth='key:'+('a'*64),error=ConnectionError):
        ws=Fake(frames); states=[]
        with patch.object(r,'NoRedirectConnect',return_value=ws),patch.object(r,'request',side_effect=[D,{'auth':auth}]):
            with self.assertRaises(error): await r.session(I,states.append,lambda _: 'verified')
        return ws,states
    async def test_subscribe_and_ping(self):
        ws,states=await self.run_frames([{'event':'pusher:connection_established','data':json.dumps({'socket_id':'1.2'})},{'event':'pusher_internal:subscription_succeeded','channel':C},{'event':'pusher:ping'},{'event':'donation.test','channel':C}]); self.assertEqual(states,['connecting','subscribed']); self.assertEqual([x['event'] for x in ws.sent],['pusher:subscribe','pusher:pong']); self.assertEqual(ws.sent[0]['data']['channel'],C)
    async def test_wrong_channel(self):
        await self.run_frames([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}},{'event':'pusher_internal:subscription_succeeded','channel':'other'}],error=r.Invalid)
    async def test_invalid_signature(self):
        await self.run_frames([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}}],auth='wrong',error=r.Invalid)
    async def test_rejected(self):
        with self.assertRaises(r.Rejected): await r.session(I,lambda _:None,lambda _:'rejected')
class Supervisor(unittest.IsolatedAsyncioTestCase):
    async def test_disable_cancels_session_and_clears_metrics(self):
        current=[('ready',I)]; stop=asyncio.Event(); started=asyncio.Event(); cancelled=asyncio.Event(); records=[]
        async def fake(identity,state,verify,metric):
            metric('authenticated'); state('subscribed'); started.set()
            try: await asyncio.Future()
            finally: cancelled.set()
        with patch.object(r,'reconnect',fake):
            task=asyncio.create_task(r.supervise(lambda:current[0],lambda _:None,stop,lambda _: 'verified',details=lambda state,data:records.append((state,data)),interval=.01))
            try:
                await asyncio.wait_for(started.wait(),1)
                await asyncio.sleep(.03)
                current[0]=('disabled',None)
                await asyncio.wait_for(cancelled.wait(),1)
                await asyncio.sleep(.03)
                self.assertTrue(any(state=='subscribed' and data['connected_at'] for state,data in records))
                self.assertEqual(records[-1],('disabled',dict(connected_at=None,last_authentication=None,reconnections=0)))
            finally:
                stop.set(); await asyncio.wait_for(task,1)
        self.assertEqual(records[-1][0],'stopped')
    async def test_bounded_timeout(self):
        async def pending(*args): await asyncio.Future()
        with patch.object(r.asyncio,'to_thread',pending),patch.object(r.asyncio,'wait_for',wraps=asyncio.wait_for) as wait:
            task=asyncio.create_task(r.bounded(lambda:None)); await asyncio.sleep(0); task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
            self.assertEqual(wait.call_args.kwargs['timeout'],12)
class Events(unittest.TestCase):
    def payload(self):
        d=dict(event_id='12345678-1234-1234-1234-123456789abc',controller_uuid=I[1],issued_at=100,expires_at=130,test=True)
        d['signature']=r.hmac.new(r.hashlib.sha256(I[2].encode()).hexdigest().encode(),f"fpp-test-v1:{C}:{d['event_id']}:100:130".encode(),r.hashlib.sha256).hexdigest()
        return d
    def test_valid_duplicate(self):
        seen={}; d=self.payload(); self.assertTrue(r.accept_test(I,C,d,seen,100)); self.assertFalse(r.accept_test(I,C,d,seen,101))
    def test_invalid(self):
        for change in [dict(test=False),dict(signature='a'*64),dict(controller_uuid='other'),dict(issued_at=True),dict(extra=1)]:
            self.assertFalse(r.accept_test(I,C,self.payload()|change,{},100))
    def test_expiry(self): self.assertFalse(r.accept_test(I,C,self.payload(),{},130))
    def test_wrong_channel(self): self.assertFalse(r.accept_test(I,'other',self.payload(),{},100))
if __name__=='__main__': unittest.main()
