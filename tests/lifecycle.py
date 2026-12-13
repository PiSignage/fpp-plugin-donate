import sys
import unittest
from pathlib import Path
import tempfile
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daemon'))
from service import Lifecycle, snapshot, origin, publish

class Tests(unittest.TestCase):
    def setUp(self):
        self.current = ('disabled', None)
        self.calls = []
        self.result = 'verified'
        self.life = Lifecycle(lambda: self.current, self.request)
    def request(self, identity):
        self.calls.append(identity)
        return self.result
    def ready(self):
        self.current = ('ready', ('https://example.org', 'id', 'token'))
    def test_disabled(self):
        self.assertEqual(self.life.tick(0), 'disabled'); self.assertFalse(self.calls)
    def test_unpaired(self):
        self.current=('unpaired',None); self.assertEqual(self.life.tick(0),'unpaired'); self.assertFalse(self.calls)
    def test_verified(self):
        self.ready(); self.assertEqual(self.life.tick(0),'verified'); self.life.tick(59); self.assertEqual(len(self.calls),1); self.life.tick(60); self.assertEqual(len(self.calls),2)
    def test_disable(self):
        self.ready(); self.life.tick(0); self.current=('disabled',None); self.assertEqual(self.life.tick(1),'disabled'); self.life.tick(100); self.assertEqual(len(self.calls),1)
    def test_unpair(self):
        self.ready(); self.life.tick(0); self.current=('unpaired',None); self.assertEqual(self.life.tick(1),'unpaired')
    def test_retry(self):
        self.ready(); self.result='unavailable'; self.life.tick(0); self.life.tick(4); self.assertEqual(len(self.calls),1); self.life.tick(5); self.life.tick(14); self.assertEqual(len(self.calls),2); self.result='verified'; self.assertEqual(self.life.tick(15),'verified')
    def test_rejected(self):
        self.ready(); self.result='rejected'; self.assertEqual(self.life.tick(0),'rejected'); self.life.tick(59); self.assertEqual(len(self.calls),1)
    def test_changed(self):
        self.ready(); self.life.tick(0); self.current=('ready',('https://example.org','id','new')); self.life.tick(1); self.assertEqual(len(self.calls),2)
    def test_inflight(self):
        self.ready()
        def request(_):
            self.current=('disabled',None); return 'verified'
        self.life.request=request; self.assertEqual(self.life.tick(0),'starting'); self.assertEqual(self.life.tick(1),'disabled')
    def test_origins(self):
        for url in ['http://example.org','https://a@b','https://a/path','https://a?x','https://a#x']:
            with self.subTest(url=url), self.assertRaises(ValueError): origin(url)
        self.assertEqual(origin('https://example.org:8443'),('example.org',8443))
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); p=d/'fpp-plugin-donate-private'; p.mkdir(mode=0o700)
            c=d/'plugin.fpp-plugin-donate.json'; c.write_text(json.dumps({'schema_version':1,'enabled':True,'server_url':'https://example.org'})); c.chmod(0o600)
            self.assertEqual(snapshot(d),('unpaired',None))
            k=p/'credentials.json'; k.write_text(json.dumps({'server_url':'https://example.org','controller_uuid':'12345678-1234-1234-1234-123456789abc','token':'a'*64})); k.chmod(0o600)
            self.assertEqual(snapshot(d)[0],'ready'); k.chmod(0o644)
            with self.assertRaises(ValueError): snapshot(d)
    def test_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'status.json'; publish(p,'verified'); self.assertEqual(set(json.loads(p.read_text())),{'state','updated_at'}); self.assertEqual(p.stat().st_mode&0o777,0o600)

if __name__=='__main__': unittest.main()
