import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daemon'))
import action_matcher as m
import donation
from donation import I, C, r
from replay import ReplayLedger
from websocket import Fake, D

FIXTURE = json.loads(Path(__file__).with_name('action_matching.json').read_text())


class Matching(unittest.TestCase):
    def setUp(self):
        self.config = copy.deepcopy(FIXTURE['config'])
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.file = self.path / 'actions.json'

    def save(self):
        self.file.write_text(json.dumps(self.config))
        self.file.chmod(0o600)

    def test_shared_cases(self):
        for case in FIXTURE['cases']:
            with self.subTest(case=case['name']):
                config = self.config | case['changes']
                result = m.match(config, case['amount'], case['currency'], case['demo'])
                self.assertEqual(result['id'] if result else None, case['expected'])

    def test_disabled_default(self):
        self.assertEqual(m.load(self.path), m.defaults())
        self.assertIsNone(m.match(m.defaults(), 500, 'GBP', True))

    def test_latest_config(self):
        self.save()
        self.assertEqual(m.match(m.load(self.path), 500, 'GBP', True)['id'], 'b'*32)
        self.config['enabled'] = False
        self.save()
        self.assertIsNone(m.match(m.load(self.path), 500, 'GBP', True))

    def test_invalid_config(self):
        for changes in [
            {'command':'Reboot','args':['true']}, {'command':'URL','args':['https://example.com']},
            {'args':[]}, {'args':['']}, {'args':['Thank You','-1']}, {'args':['Thank You','101']},
            {'args':['Thank You','0','0','yes']}, {'args':['Thank You','0','0','true','extra']},
            {'min_minor':True}, {'max_minor':99}, {'id':'bad'}, {'currency':'gbp'},
            {'name':'bad\nname'}, {'args':['x'*257]},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bad=copy.deepcopy(self.config)
                bad['actions'][0].update(changes)
                m.validate(bad)

    def test_invalid_event_values(self):
        for amount, currency, demo in [(0,'GBP',True),(True,'GBP',True),(4294967296,'GBP',True),(100,'gbp',True),(100,'GBP',1)]:
            with self.subTest(amount=amount,currency=currency,demo=demo), self.assertRaises(ValueError):
                m.match(self.config,amount,currency,demo)

    def test_unsafe_permissions(self):
        self.save()
        self.file.chmod(0o644)
        with self.assertRaises(ValueError): m.load(self.path)

    def test_symlink(self):
        self.file.symlink_to('/dev/null')
        with self.assertRaises(OSError): m.load(self.path)

    def test_large_config(self):
        self.file.write_bytes(b'a'*65537)
        self.file.chmod(0o600)
        with self.assertRaises(ValueError): m.load(self.path)

    def test_invalid_json(self):
        self.file.write_text('{')
        self.file.chmod(0o600)
        with self.assertRaises(ValueError): m.load(self.path)

    def test_preview_does_not_execute(self):
        self.save()
        event=donation.Donation().payload()
        with patch('time.time',return_value=101), self.assertLogs('action_matcher',level='INFO') as logs:
            result=m.dry_run(self.path,event)
        self.assertEqual(result['id'],'b'*32)
        self.assertIn('not executed',logs.output[0])
        self.assertNotIn('Bigger donation',logs.output[0])
        self.assertNotIn('Thank You',logs.output[0])
        self.assertEqual(json.loads(self.file.read_text()),self.config)

    def test_expired(self):
        self.save()
        with patch('time.time',return_value=130):
            self.assertIsNone(m.dry_run(self.path,donation.Donation().payload()))

    def test_corrupt_storage_is_nonfatal(self):
        self.file.write_text('bad')
        self.file.chmod(0o600)
        with self.assertLogs('action_matcher',level='WARNING'):
            self.assertIsNone(m.dry_run(self.path,donation.Donation().payload()))


class SessionMatching(unittest.IsolatedAsyncioTestCase):
    async def run_session(self, frames, config=True):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            file=path/'actions.json'
            file.write_text(json.dumps(FIXTURE['config']) if config else 'bad')
            file.chmod(0o600)
            ledger=ReplayLedger(path,I)
            ws=Fake([{'event':'pusher:connection_established','data':{'socket_id':'1.2'}},
                     {'event':'pusher_internal:subscription_succeeded','channel':C},*frames])
            with patch.object(r,'NoRedirectConnect',return_value=ws), patch.object(r,'request',side_effect=[D,{'auth':'key:'+('a'*64)}]), patch('time.time',return_value=101), patch.object(m,'dry_run',wraps=m.dry_run) as dry:
                with self.assertRaises(ConnectionError):
                    await r.session(I,lambda _:None,lambda _:'verified',seen=ledger)
                return dry.call_count,dict(ledger.items()),ws.sent

    async def test_only_new_accepted_event_matches(self):
        data=donation.Donation().payload()
        valid={'event':'donation.completed','channel':C,'data':data}
        tampered={'event':'donation.completed','channel':C,'data':data|{'signature':'a'*64}}
        wrong={'event':'donation.completed','channel':'wrong','data':data}
        with self.assertLogs('action_matcher',level='INFO') as logs:
            count,pending,sent=await self.run_session([wrong,tampered,valid,valid])
        self.assertEqual(count,1)
        self.assertIn(data['delivery_id'],pending)
        self.assertIn('not executed',logs.output[0])
        self.assertEqual([msg['event'] for msg in sent],['pusher:subscribe'])

    async def test_corrupt_config_preserves_receipt(self):
        data=donation.Donation().payload()
        with self.assertLogs('action_matcher',level='WARNING'):
            count,pending,_=await self.run_session([{'event':'donation.completed','channel':C,'data':data}],False)
        self.assertEqual(count,1)
        self.assertIn(data['delivery_id'],pending)


if __name__=='__main__': unittest.main()
