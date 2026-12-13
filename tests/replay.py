import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
from replay import ReplayLedger
from websocket import Events, I, C, r

class Replay(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name); self.ledger=ReplayLedger(self.path,I)
        self.event=Events().payload()
    def accept(self, ledger=None, now=100, event=None):
        return r.accept_test(I,C,event or self.event,ledger or self.ledger,now)
    def test_restart(self):
        self.assertTrue(self.accept()); self.assertFalse(self.accept(ReplayLedger(self.path,I),101))
    def test_invalid_no_write(self):
        self.assertFalse(self.accept(event=self.event|{'signature':'a'*64})); self.assertFalse((self.path/'replay.json').exists())
    def test_scope(self):
        self.assertTrue(self.accept()); self.assertTrue(ReplayLedger(self.path, I[:2]+('b'*64,)).claim(self.event['event_id'],130,101)); self.assertFalse(self.accept(now=102))
    def test_expiry_and_rollback(self):
        self.assertTrue(self.accept()); self.assertTrue(self.ledger.claim('a'*36,160,130)); self.assertFalse(self.accept(now=101))
    def test_capacity(self):
        with patch('replay.LIMIT',1):
            self.assertTrue(self.accept()); self.assertFalse(self.ledger.claim('a'*36,131,101)); self.assertTrue(self.ledger.claim('a'*36,160,130))
    def test_corrupt(self):
        p=self.path/'replay.json'; p.write_text('{'); p.chmod(0o600)
        with self.assertRaises(ValueError): self.accept()
    def test_symlink(self):
        (self.path/'replay.json').symlink_to(self.path/'missing')
        with self.assertRaises(OSError): self.accept()
    def test_write_failure(self):
        with patch('replay.os.replace',side_effect=OSError):
            with self.assertRaises(OSError): self.accept()
        self.assertTrue(self.accept())
    def test_permissions(self):
        self.assertTrue(self.accept()); self.assertEqual((self.path/'replay.json').stat().st_mode & 0o777,0o600)
    def test_lock_contention(self):
        import fcntl
        self.assertTrue(self.accept())
        with (self.path/'replay.lock').open('rb') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError): self.accept()
if __name__=='__main__': unittest.main()
