import asyncio
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
import action_executor as executor
import action_matcher as matcher
import execution_journal as journal
import donation
from donation import I,C,r
from replay import ReplayLedger
from websocket import Fake,D

FIXTURE=json.loads(Path(__file__).with_name('action_matching.json').read_text())['config']
ACTION=FIXTURE['actions'][1]

def event(**changes):
    return donation.Donation().payload(**changes)

class Journal(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        self.file=self.directory/'action-executions.json'
        self.journal=journal.ExecutionJournal(self.directory)
        self.event=event()

    def test_reserve_restart_and_finish(self):
        self.assertTrue(self.journal.reserve(self.event,ACTION,101))
        self.assertEqual(self.file.stat().st_mode&0o777,0o600)
        again=journal.ExecutionJournal(self.directory)
        self.assertFalse(again.reserve(self.event,ACTION,102))
        again.finish(self.event['delivery_id'],'http_success',200,103)
        data=json.loads(self.file.read_text())
        self.assertEqual(data['entries'][0]['state'],'http_success')
        self.assertEqual(data['entries'][0]['http_status'],200)
        self.assertFalse(again.reserve(self.event,ACTION,104))
        self.assertNotIn('args',data['entries'][0])
        self.assertNotIn('signature',data['entries'][0])

    def test_duplicate_donation_different_delivery(self):
        self.assertTrue(self.journal.reserve(self.event,ACTION,101))
        self.assertFalse(self.journal.reserve(event(donation_uuid=self.event['donation_uuid']),ACTION,102))

    def test_incomplete_attempt_never_retries(self):
        self.assertTrue(self.journal.reserve(self.event,ACTION,101))
        pending=json.loads(self.file.read_text())['entries'][0]
        self.assertEqual(pending['state'],'attempting')
        self.assertIsNone(pending['finished_at'])
        self.assertFalse(journal.ExecutionJournal(self.directory).reserve(self.event,ACTION,102))

    def test_expired_reservation(self):
        with self.assertRaises(ValueError): self.journal.reserve(self.event,ACTION,130)

    def test_clock_rollback(self):
        self.journal.reserve(self.event,ACTION,105)
        with self.assertRaises(ValueError): self.journal.reserve(event(),ACTION,104)

    def test_full_preserves_valid_attempts(self):
        with patch.object(journal,'LIMIT',2):
            self.assertTrue(self.journal.reserve(self.event,ACTION,101))
            self.assertTrue(self.journal.reserve(event(),ACTION,101))
            with self.assertRaises(ValueError): self.journal.reserve(event(),ACTION,102)
            self.assertTrue(self.journal.reserve(event(issued_at=130,expires_at=160),ACTION,130))
            self.assertEqual(len(json.loads(self.file.read_text())['entries']),2)

    def test_invalid_file_never_overwritten(self):
        self.file.write_text('bad')
        self.file.chmod(0o600)
        with self.assertRaises(ValueError): self.journal.reserve(self.event,ACTION,101)
        self.assertEqual(self.file.read_text(),'bad')

    def test_insecure_file(self):
        self.journal.reserve(self.event,ACTION,101)
        self.file.chmod(0o644)
        with self.assertRaises(ValueError): self.journal.reserve(event(),ACTION,102)

    def test_symlink(self):
        self.file.symlink_to('/dev/null')
        with self.assertRaises(OSError): self.journal.reserve(self.event,ACTION,101)

    def test_atomic_failure(self):
        with patch('execution_journal.os.replace',side_effect=OSError('disk')):
            with self.assertRaises(OSError): self.journal.reserve(self.event,ACTION,101)
        self.assertFalse(self.file.exists())

class Process(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.directory=self.root/'fpp-plugin-donate-private'
        self.directory.mkdir(mode=0o700)
        self.file=self.directory/'actions.json'
        self.history=self.directory/'action-executions.json'
        self.config=copy.deepcopy(FIXTURE)|{'execute_enabled':True}
        self.save()
        self.event=event()
        self.clock=patch('time.time',return_value=101)
        self.clock.start();self.addCleanup(self.clock.stop)
        self.pairing=patch.object(executor,'snapshot',return_value=('ready',I))
        self.snapshot=self.pairing.start();self.addCleanup(self.pairing.stop)

    def save(self):
        self.file.write_text(json.dumps(self.config));self.file.chmod(0o600)

    async def test_matching_and_reservation_before_send(self):
        async def send(action,expires,check):
            self.assertTrue(check())
            self.assertEqual(action,ACTION)
            self.assertEqual(expires,130)
            self.assertEqual(json.loads(self.history.read_text())['entries'][0]['state'],'attempting')
            return 'http_success',200
        with patch.object(executor,'send_command',side_effect=send) as sender:
            await executor.process_donation(self.directory,self.event,I)
            await executor.process_donation(self.directory,self.event,I)
            self.assertEqual(sender.call_count,1)
        self.assertEqual(json.loads(self.history.read_text())['entries'][0]['state'],'http_success')

    async def test_flags_default_off_no_match_or_real(self):
        for changes,event_changes in [({'execute_enabled':False},{}),({'enabled':False},{}),({'demo_enabled':False},{}),({}, {'amount_minor':1}),({}, {'demo':False,'provider':'stripe'})]:
            self.config=copy.deepcopy(FIXTURE)|{'execute_enabled':True}|changes;self.save()
            with patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
                await executor.process_donation(self.directory,self.event|event_changes,I)
                sender.assert_not_called()
        self.assertFalse(self.history.exists())

    async def test_legacy_settings_dry_run(self):
        self.config.pop('execute_enabled');self.save()
        with patch.object(matcher,'dry_run',wraps=matcher.dry_run) as dry,patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
            await executor.process_donation(self.directory,self.event,I)
            dry.assert_called_once();sender.assert_not_called()

    async def test_invalid_flag_fails_closed(self):
        self.config['execute_enabled']='true';self.save()
        with patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_not_called()

    async def test_expired(self):
        with patch('time.time',return_value=130),patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_not_called()
        self.assertFalse(self.history.exists())

    async def test_unsafe_journal_no_send(self):
        self.history.write_text('bad');self.history.chmod(0o600)
        with patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_not_called()

    async def test_cancel_preserves_unknown(self):
        with patch.object(executor,'send_command',new_callable=AsyncMock,side_effect=asyncio.CancelledError) as sender:
            with self.assertRaises(asyncio.CancelledError):
                await executor.process_donation(self.directory,self.event,I)
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_awaited_once()
        self.assertEqual(json.loads(self.history.read_text())['entries'][0]['state'],'unknown')

    async def test_http_error_is_not_retried(self):
        with patch.object(executor,'send_command',new_callable=AsyncMock,return_value=('http_error',503)) as sender:
            await executor.process_donation(self.directory,self.event,I)
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_awaited_once()
        self.assertEqual(json.loads(self.history.read_text())['entries'][0]['http_status'],503)

    async def test_result_storage_failure_never_retries(self):
        with patch.object(journal.ExecutionJournal,'finish',side_effect=OSError('disk full')),patch.object(executor,'send_command',new_callable=AsyncMock,return_value=('http_success',200)) as sender:
            await executor.process_donation(self.directory,self.event,I)
            await executor.process_donation(self.directory,self.event,I)
            sender.assert_awaited_once()
        self.assertEqual(json.loads(self.history.read_text())['entries'][0]['state'],'attempting')

    async def test_config_changed_before_send(self):
        async def send(action,expires,check):
            self.config['execute_enabled']=False;self.save()
            self.assertFalse(check())
            return 'config_changed',None
        with patch.object(executor,'send_command',side_effect=send):
            await executor.process_donation(self.directory,self.event,I)
        self.assertEqual(json.loads(self.history.read_text())['entries'][0]['state'],'config_changed')

    async def test_pairing_changed_before_send(self):
        async def send(action,expires,check):
            self.snapshot.return_value=('disabled',None)
            self.assertFalse(check())
            return 'config_changed',None
        with patch.object(executor,'send_command',side_effect=send):
            await executor.process_donation(self.directory,self.event,I)

    async def test_real_local_snapshot_check(self):
        from service import snapshot
        config=self.root/'plugin.fpp-plugin-donate.json'
        config.write_text(json.dumps({'schema_version':1,'enabled':True,'server_url':I[0]}));config.chmod(0o600)
        credentials=self.directory/'credentials.json'
        credentials.write_text(json.dumps({'server_url':I[0],'controller_uuid':I[1],'token':I[2]}));credentials.chmod(0o600)
        async def send(action,expires,check):
            self.assertTrue(check())
            config.write_text(json.dumps({'schema_version':1,'enabled':False,'server_url':I[0]}))
            self.assertFalse(check())
            return 'config_changed',None
        with patch.object(executor,'snapshot',side_effect=snapshot),patch.object(executor,'send_command',side_effect=send):
            await executor.process_donation(self.directory,self.event,I)

    async def test_session_only_authenticated_new_event_executes_and_receipt_persists(self):
        good={'event':'donation.completed','channel':C,'data':self.event}
        bad={'event':'donation.completed','channel':C,'data':self.event|{'signature':'f'*64}}
        wrong=good|{'channel':'wrong'}
        ledger=ReplayLedger(self.directory,I)
        ws=Fake([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}},
                 {'event':'pusher_internal:subscription_succeeded','channel':C},wrong,bad,good,good])
        async def send(action,expires,check):
            self.assertIn(self.event['delivery_id'],dict(ledger.items()))
            return 'http_success',200
        with patch.object(r,'NoRedirectConnect',return_value=ws),patch.object(r,'request',side_effect=[D,{'auth':'key:'+('a'*64)}]),patch.object(executor,'send_command',side_effect=send) as sender:
            with self.assertRaises(ConnectionError):
                await r.session(I,lambda _:None,lambda _:'verified',seen=ledger)
            self.assertEqual(sender.call_count,1)
        self.assertIn(self.event['delivery_id'],dict(ledger.items()))

    async def test_session_journal_failure_still_preserves_receipt(self):
        self.history.write_text('invalid');self.history.chmod(0o600)
        ledger=ReplayLedger(self.directory,I)
        ws=Fake([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}},
                 {'event':'pusher_internal:subscription_succeeded','channel':C},
                 {'event':'donation.completed','channel':C,'data':self.event}])
        with patch.object(r,'NoRedirectConnect',return_value=ws),patch.object(r,'request',side_effect=[D,{'auth':'key:'+('a'*64)}]),patch.object(executor,'send_command',new_callable=AsyncMock) as sender:
            with self.assertRaises(ConnectionError):
                await r.session(I,lambda _:None,lambda _:'verified',seen=ledger)
            sender.assert_not_called()
        self.assertIn(self.event['delivery_id'],dict(ledger.items()))

class Transport(unittest.IsolatedAsyncioTestCase):
    async def run_transport(self,response,check=lambda:True):
        seen=[]
        async def handler(reader,writer):
            try:
                header=await reader.readuntil(b'\r\n\r\n')
                length=int(next(x.split(b':',1)[1] for x in header.split(b'\r\n') if x.lower().startswith(b'content-length:')))
                body=await reader.readexactly(length)
                seen.append((header,body))
                if response is not None:
                    writer.write(response);await writer.drain()
                else:
                    await reader.read()
            except (OSError,asyncio.IncompleteReadError):
                pass
            finally:
                writer.close();await writer.wait_closed()
        server=await asyncio.start_server(handler,'127.0.0.1',0)
        try:
            import time
            with patch.object(executor,'PORT',server.sockets[0].getsockname()[1]),patch.object(executor,'TIMEOUT',0.2):
                result=await executor.send_command({'command':'Start Playlist','args':['Thank You / 1','false','']},time.time()+5,check)
            await asyncio.sleep(0.01)
            return result,seen
        finally:
            server.close();await server.wait_closed()

    async def test_post_encoded_command_and_json_args(self):
        result,seen=await self.run_transport(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n')
        self.assertEqual(result,('http_success',200))
        self.assertEqual(len(seen),1)
        header,body=seen[0]
        self.assertIn(b'POST /api/command/Start%20Playlist HTTP/1.1',header)
        self.assertIn(b'Content-Type: application/json',header)
        self.assertNotIn(b'Authorization',header)
        self.assertEqual(json.loads(body),['Thank You / 1','false',''])

    async def test_redirect_not_followed(self):
        result,seen=await self.run_transport(b'HTTP/1.1 302 Found\r\nLocation: https://example.com/\r\n\r\n')
        self.assertEqual(result,('http_error',302));self.assertEqual(len(seen),1)

    async def test_timeout_unknown(self):
        result,seen=await self.run_transport(None)
        self.assertEqual(result,('unknown',None));self.assertEqual(len(seen),1)

    async def test_malformed_response_unknown(self):
        result,_=await self.run_transport(b'INVALID\r\n\r\n')
        self.assertEqual(result,('unknown',None))

    async def test_changed_settings_no_request(self):
        result,seen=await self.run_transport(b'HTTP/1.1 200 OK\r\n\r\n',check=lambda:False)
        self.assertEqual(result,('config_changed',None));self.assertFalse(seen)

if __name__=='__main__': unittest.main()
