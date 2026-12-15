import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import donation
from donation import ReplayLedger, I, C, r

class PersistentReceipts(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name); self.data=donation.Donation().payload()
        self.key=self.data['delivery_id']
    def ledger(self): return ReplayLedger(self.path,I)
    def accept(self, now=100): return r.accept_donation(I,C,self.data,self.ledger(),now)
    def pending(self, now=101):
        with patch('time.time',return_value=now): return dict(self.ledger().items())
    def test_restart(self):
        self.assertTrue(self.accept()); self.assertFalse(self.accept(101))
        self.assertEqual(self.pending()[self.key][1],250)
    def test_ack_removal_preserves_replay(self):
        self.assertTrue(self.accept())
        with patch('time.time',return_value=101): self.ledger().pop(self.key,None)
        self.assertEqual(self.pending(),{}); self.assertFalse(self.accept(102))
    def test_grace(self):
        self.assertTrue(self.accept()); self.assertFalse(self.accept(130))
        self.assertIn(self.key,self.pending(249)); self.assertEqual(self.pending(250),{})
    def test_atomic_failure(self):
        with patch('replay.os.replace',side_effect=OSError):
            with self.assertRaises(OSError): self.accept()
        self.assertEqual(self.pending(),{}); self.assertTrue(self.accept())
    def test_identity_isolation(self):
        self.assertTrue(self.accept())
        with patch('time.time',return_value=101):
            self.assertEqual(dict(ReplayLedger(self.path,I[:2]+('b'*64,)).items()),{})
    def test_legacy_ledger(self):
        import json
        p=self.path/'replay.json'; p.write_text(json.dumps({'version':1,'high_water':99,'entries':{}})); p.chmod(0o600)
        self.assertTrue(self.accept()); self.assertIn(self.key,self.pending())

if __name__=='__main__': unittest.main()
