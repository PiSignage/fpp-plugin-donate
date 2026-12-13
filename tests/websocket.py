import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
import reverb_client as r
I=('https://example.org','12345678-1234-1234-1234-123456789abc','a'*64)
C='private-fpp.controller.'+I[1]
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
if __name__=='__main__': unittest.main()
