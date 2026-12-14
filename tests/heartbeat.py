import asyncio
import unittest
from unittest.mock import patch
from websocket import r, I, C, D, Fake

class Heartbeat(unittest.IsolatedAsyncioTestCase):
    async def test_connecting_then_subscribed(self):
        ready=asyncio.Event(); reports=[]
        async def send(fn, identity, path, body):
            self.assertEqual((identity,path),(I,r.HEARTBEAT_PATH)); reports.append(body)
            if len(reports)==1: ready.set()
            else: raise r.Rejected()
            return {'accepted':True}
        with patch.object(r,'bounded',send):
            with self.assertRaises(r.Rejected): await r.heartbeat(I,C,ready,lambda:3)
        self.assertEqual(reports,[dict(state='connecting',plugin_version='0.10.0',reconnections=3),dict(state='subscribed',plugin_version='0.10.0',reconnections=3,channel=C)])
    async def test_temporary_failure_retries(self):
        ready=asyncio.Event(); ready.set(); calls=[]
        async def send(*args):
            calls.append(args)
            if len(calls)==1: raise ConnectionError()
            raise r.Rejected()
        with patch.object(r,'bounded',send),patch.object(r.random,'uniform',return_value=0):
            with self.assertRaises(r.Rejected): await r.heartbeat(I,C,ready,lambda:0)
        self.assertEqual(len(calls),2)
    async def test_invalid_ack_retries(self):
        ready=asyncio.Event(); ready.set(); calls=[]
        async def send(*args):
            calls.append(args)
            if len(calls)==1: return {'accepted':False}
            raise r.Rejected()
        with patch.object(r,'bounded',send),patch.object(r.random,'uniform',return_value=0):
            with self.assertRaises(r.Rejected): await r.heartbeat(I,C,ready,lambda:0)
        self.assertEqual(len(calls),2)
    async def test_rejection_cancels_receiver(self):
        closed=asyncio.Event(); entered=asyncio.Event()
        class Socket(Fake):
            async def recv(self): entered.set(); await asyncio.Future()
            async def __aexit__(self,*args): closed.set()
        async def report(*args): await entered.wait(); raise r.Rejected()
        with patch.object(r,'NoRedirectConnect',return_value=Socket([])),patch.object(r,'request',return_value=D),patch.object(r,'heartbeat',report):
            with self.assertRaises(r.Rejected): await r.session(I,lambda _:None,lambda _:'verified',retries=lambda:0)
        self.assertTrue(closed.is_set())
    async def test_receiver_failure_cancels_reporter(self):
        cancelled=asyncio.Event()
        async def report(*args):
            try: await asyncio.Future()
            finally: cancelled.set()
        with patch.object(r,'NoRedirectConnect',return_value=Fake([])),patch.object(r,'request',return_value=D),patch.object(r,'heartbeat',report):
            with self.assertRaises(ConnectionError): await r.session(I,lambda _:None,lambda _:'verified',retries=lambda:0)
        self.assertTrue(cancelled.is_set())
    async def test_slow_report_does_not_block_ping(self):
        ping=asyncio.Event(); started=asyncio.Event()
        class Socket(Fake):
            async def recv(self):
                await started.wait()
                return await super().recv()
            async def send(self,s):
                await super().send(s)
                if self.sent[-1]['event']=='pusher:pong': ping.set()
        async def report(*args): started.set(); await asyncio.Future()
        with patch.object(r,'NoRedirectConnect',return_value=Socket([{'event':'pusher:ping'}])),patch.object(r,'request',return_value=D),patch.object(r,'heartbeat',report):
            with self.assertRaises(ConnectionError): await asyncio.wait_for(r.session(I,lambda _:None,lambda _:'verified',retries=lambda:0),2)
        self.assertTrue(ping.is_set())
if __name__=='__main__': unittest.main()
