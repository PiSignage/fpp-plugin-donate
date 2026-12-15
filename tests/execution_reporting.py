import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
from execution_journal import ExecutionJournal,scope_for,REPORT_GRACE
import execution_journal as j
import action_executor as executor
import donation
from donation import I,C,r
from replay import ReplayLedger
from websocket import Fake,D

CONFIG=json.loads(Path(__file__).with_name('action_matching.json').read_text())['config']|{'execute_enabled':True}
ACTION=CONFIG['actions'][1]
SCOPE=scope_for(I)

def report_metadata(event,identity=I,channel=C):
    return {'scope':scope_for(identity),'event_id':event['event_id'],'channel':channel,'ack_state':None,'ack_result':None}

class Outbox(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.file=self.path/'action-executions.json'
        self.journal=ExecutionJournal(self.path)
        self.event=donation.Donation().payload()

    def reserve(self,event=None):
        event=event or self.event
        return self.journal.reserve(event,ACTION,101,report_metadata(event))

    def test_reservation_and_report_are_atomic_and_persistent(self):
        self.assertTrue(self.reserve())
        self.assertEqual(ReplayLedger(self.path,I).scope,SCOPE)
        reopened=ExecutionJournal(self.path)
        pending=reopened.pending_reports(SCOPE,102)
        self.assertEqual(len(pending),1)
        body=pending[0]
        self.assertEqual(body['state'],'attempting')
        self.assertIsNone(body['finished_at'])
        self.assertEqual(set(body),{'event_id','delivery_id','channel','action_id','command','started_at','finished_at','state','http_status'})
        self.assertNotIn(I[2],self.file.read_text().replace(SCOPE,''))
        self.assertNotIn('args',body)

    def test_final_result_report_acknowledgement_survives_restart(self):
        self.reserve()
        self.journal.finish(self.event['delivery_id'],'http_success',200,102)
        body=self.journal.pending_reports(SCOPE,103)[0]
        self.assertEqual(body['state'],'http_success');self.assertEqual(body['http_status'],200)
        self.assertTrue(self.journal.acknowledge_report(SCOPE,body['delivery_id'],body['state'],True))
        self.assertEqual(ExecutionJournal(self.path).pending_reports(SCOPE,104),[])
        self.assertFalse(self.journal.reserve(self.event,ACTION,104,report_metadata(self.event)))

    def test_acking_old_snapshot_cannot_discard_new_result(self):
        self.reserve();old=self.journal.pending_reports(SCOPE,102)[0]
        self.journal.finish(old['delivery_id'],'unknown',None,103)
        self.assertFalse(self.journal.acknowledge_report(SCOPE,old['delivery_id'],old['state'],True))
        self.assertEqual(self.journal.pending_reports(SCOPE,104)[0]['state'],'unknown')

    def test_ack_attempt_then_final(self):
        self.reserve();key=self.event['delivery_id']
        self.assertTrue(self.journal.acknowledge_report(SCOPE,key,'attempting',True))
        self.assertEqual(self.journal.pending_reports(SCOPE,102),[])
        self.journal.finish(key,'http_error',503,103)
        self.assertEqual(self.journal.pending_reports(SCOPE,104)[0]['http_status'],503)

    def test_rejected_report_not_retried(self):
        self.reserve();key=self.event['delivery_id']
        self.journal.finish(key,'unknown',None,102)
        self.assertTrue(self.journal.acknowledge_report(SCOPE,key,'unknown',False))
        self.assertEqual(self.journal.pending_reports(SCOPE,103),[])
        self.assertEqual(json.loads(self.file.read_text())['reports'][key]['ack_result'],'rejected')

    def test_scope_and_expiry(self):
        self.reserve()
        self.assertEqual(self.journal.pending_reports('f'*64,102),[])
        self.assertFalse(self.journal.acknowledge_report('f'*64,self.event['delivery_id'],'attempting',True))
        self.assertEqual(len(self.journal.pending_reports(SCOPE,130+REPORT_GRACE-1)),1)
        self.assertEqual(self.journal.pending_reports(SCOPE,130+REPORT_GRACE),[])

    def test_legacy_record_is_not_retroactively_reported(self):
        self.assertTrue(self.journal.reserve(self.event,ACTION,101))
        self.assertEqual(self.journal.pending_reports(SCOPE,102),[])
        new=donation.Donation().payload()
        self.assertTrue(self.reserve(new))
        self.assertEqual(len(self.journal.pending_reports(SCOPE,102)),1)

    def test_invalid_report_metadata_blocks_execution_reservation(self):
        meta=report_metadata(self.event)|{'channel':'bad'}
        with self.assertRaises(ValueError):
            self.journal.reserve(self.event,ACTION,101,meta)
        self.assertFalse(self.file.exists())

    def test_corrupt_metadata_fails_closed(self):
        self.reserve()
        data=json.loads(self.file.read_text());data['reports'][self.event['delivery_id']]['scope']='bad'
        self.file.write_text(json.dumps(data))
        with self.assertRaises(ValueError): self.journal.pending_reports(SCOPE,102)
        with self.assertRaises(ValueError): self.reserve(donation.Donation().payload())

    def test_unreported_results_retained_when_full(self):
        with patch.object(j,'LIMIT',1):
            self.reserve()
            self.journal.finish(self.event['delivery_id'],'http_success',200,102)
            new=donation.Donation().payload(issued_at=131,expires_at=161)
            with self.assertRaises(ValueError):
                self.journal.reserve(new,ACTION,131,report_metadata(new))
            self.journal.acknowledge_report(SCOPE,self.event['delivery_id'],'http_success',True)
            self.assertTrue(self.journal.reserve(new,ACTION,131,report_metadata(new)))
            self.assertEqual(len(json.loads(self.file.read_text())['reports']),1)

    def test_atomic_write_failure_leaves_no_attempt_or_report(self):
        with patch('execution_journal.os.replace',side_effect=OSError('disk')):
            with self.assertRaises(OSError): self.reserve()
        self.assertFalse(self.file.exists())

class Worker(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.journal=ExecutionJournal(self.path)
        self.event=donation.Donation().payload()
        self.journal.reserve(self.event,ACTION,101,report_metadata(self.event))
        self.journal.finish(self.event['delivery_id'],'http_success',200,102)

    async def cycle(self,response):
        # Stop the real worker at its first sleep, with a fake Laravel HTTPS result.
        class EndCycle(BaseException): pass
        async def sleep(_): raise EndCycle()
        with patch('time.time',return_value=103),patch.object(r,'bounded',new_callable=AsyncMock,side_effect=[response]) as request,patch.object(r.asyncio,'sleep',side_effect=sleep),patch.object(executor,'send_command',new_callable=AsyncMock) as command:
            with self.assertRaises(EndCycle):
                await r.execution_reports(I,self.journal,SCOPE)
            command.assert_not_called()
            return request

    async def test_retry_transient_network_then_acknowledge(self):
        first=await self.cycle(ConnectionError())
        first.assert_awaited_once()
        self.assertEqual(len(self.journal.pending_reports(SCOPE,103)),1)
        second=await self.cycle({'accepted':True})
        second.assert_awaited_once_with(r.request,I,r.EXECUTION_PATH,first.call_args.args[3])
        self.assertEqual(self.journal.pending_reports(SCOPE,103),[])

    async def test_permanent_rejection(self):
        await self.cycle(r.ReportRejected())
        self.assertEqual(self.journal.pending_reports(SCOPE,103),[])

    async def test_bad_ack_does_not_lose_report(self):
        await self.cycle({'accepted':False})
        self.assertEqual(len(self.journal.pending_reports(SCOPE,103)),1)

    async def test_expired_auth_retains_result(self):
        await self.cycle(r.Rejected())
        self.assertEqual(len(self.journal.pending_reports(SCOPE,103)),1)

    async def test_receiver_persists_report_and_receipt_before_command(self):
        # An independent delivery through the real receiver path.
        event=donation.Donation().payload()
        file=self.path/'actions.json';file.write_text(json.dumps(CONFIG));file.chmod(0o600)
        ledger=ReplayLedger(self.path,I)
        ws=Fake([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}},
                 {'event':'pusher_internal:subscription_succeeded','channel':C},
                 {'event':'donation.completed','channel':C,'data':event},
                 {'event':'donation.completed','channel':C,'data':event}])
        async def send(action,expires,check):
            self.assertIn(event['delivery_id'],dict(ledger.items()))
            pending=self.journal.pending_reports(SCOPE,103)
            entry=next(x for x in pending if x['delivery_id']==event['delivery_id'])
            self.assertEqual(entry['state'],'attempting')
            return 'http_success',200
        with patch.object(r,'NoRedirectConnect',return_value=ws),patch.object(r,'request',side_effect=[D,{'auth':'key:'+('a'*64)}]),patch('time.time',return_value=103),patch.object(executor,'send_command',side_effect=send) as sender:
            with self.assertRaises(ConnectionError): await r.session(I,lambda _:None,lambda _:'verified',seen=ledger)
            self.assertEqual(sender.call_count,1)
        entry=next(x for x in self.journal.pending_reports(SCOPE,104) if x['delivery_id']==event['delivery_id'])
        self.assertEqual(entry['state'],'http_success')

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_reconnect_owns_both_report_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=ReplayLedger(Path(directory),I)
            started=[asyncio.Event(),asyncio.Event()]
            stopped=[False,False]
            async def receipt_worker(*args):
                started[0].set()
                try: await asyncio.Future()
                finally: stopped[0]=True
            async def execution_worker(*args):
                started[1].set()
                try: await asyncio.Future()
                finally: stopped[1]=True
            async def connection(*args):
                await asyncio.gather(*(e.wait() for e in started))
            with patch.object(r,'durable_receipts',side_effect=receipt_worker),patch.object(r,'execution_reports',side_effect=execution_worker),patch.object(r,'reconnect_loop',side_effect=connection):
                await asyncio.wait_for(r.reconnect(I,lambda _:None,lambda _:'verified',ledger=ledger),1)
            self.assertEqual(stopped,[True,True])

class RequestClassification(unittest.TestCase):
    def test_http_statuses_distinguish_report_rejection_from_auth(self):
        for status,kind in [(403,r.ReportRejected),(409,r.ReportRejected),(422,r.ReportRejected),(401,r.Rejected),(404,ConnectionError),(503,ConnectionError),(429,ConnectionError)]:
            with self.subTest(status=status),patch.object(r.http.client,'HTTPSConnection') as connection:
                connection.return_value.getresponse.return_value.status=status
                with self.assertRaises(kind): r.request(I,r.EXECUTION_PATH,{'test':True})

if __name__=='__main__': unittest.main()
