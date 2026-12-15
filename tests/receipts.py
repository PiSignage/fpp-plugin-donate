import asyncio
import unittest
from unittest.mock import patch
from websocket import r, I

class StopWorker(BaseException): pass

class Receipts(unittest.IsolatedAsyncioTestCase):
    async def run_cycles(self, pending, outcomes, cycles=1):
        calls=[]
        async def send(fn, identity, path, body):
            self.assertEqual((fn,identity,path),(r.request,I,r.RECEIPT_PATH))
            calls.append(body)
            result=outcomes.pop(0)
            if isinstance(result,Exception): raise result
            return result
        async def sleep(seconds):
            nonlocal cycles
            cycles-=1
            if cycles==0: raise StopWorker()
        with patch.object(r,'bounded',send),patch.object(r.time,'time',return_value=100),patch.object(r.asyncio,'sleep',sleep):
            with self.assertRaises(StopWorker): await r.receipts(I,pending)
        return calls

    async def test_success(self):
        body={'delivery_id':'a'}; pending={'a':(body,200)}
        self.assertEqual(await self.run_cycles(pending,[{'accepted':True}]),[body]); self.assertEqual(pending,{})
    async def test_retry(self):
        body={'delivery_id':'a'}; pending={'a':(body,200)}
        self.assertEqual(await self.run_cycles(pending,[ConnectionError(),{'accepted':True}],2),[body,body]); self.assertEqual(pending,{})
    async def test_expiry(self):
        pending={'a':({},100)}
        self.assertEqual(await self.run_cycles(pending,[]),[]); self.assertEqual(pending,{})
    async def test_permanent_rejection(self):
        pending={'a':({},200)}
        await self.run_cycles(pending,[r.Invalid()],2); self.assertEqual(pending,{})
    async def test_invalid_response(self):
        pending={'a':({},200)}
        await self.run_cycles(pending,[{'accepted':False}],2); self.assertEqual(pending,{})
    async def test_independent_deliveries(self):
        a={'delivery_id':'a'}; b={'delivery_id':'b'}; pending={'a':(a,200),'b':(b,200)}
        self.assertEqual(await self.run_cycles(pending,[ConnectionError(),{'accepted':True},{'accepted':True}],2),[a,b,a]); self.assertEqual(pending,{})
    async def test_reconnect_retains_pending(self):
        calls=[]
        async def session(identity,state,verify,metric,seen,retries,pending):
            calls.append(pending)
            if len(calls)==1: pending['a']=({},200); raise ConnectionError()
            self.assertIn('a',pending); raise StopWorker()
        async def sleep(seconds): pass
        with patch.object(r,'session',session),patch.object(r.asyncio,'sleep',sleep):
            with self.assertRaises(StopWorker): await r.reconnect(I,lambda _:None,lambda _:None)
        self.assertIs(calls[0],calls[1])

if __name__=='__main__': unittest.main()
