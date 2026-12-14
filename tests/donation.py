import sys, unittest, hashlib, hmac, tempfile, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daemon'))
from websocket import I,C,r
from replay import ReplayLedger

class Donation(unittest.TestCase):
    def payload(self, **changes):
        d={k:str(uuid.uuid4()) for k in ('event_id','delivery_id','controller_uuid','organization_uuid','donation_uuid','station_uuid')}
        d.update(controller_uuid=I[1],issued_at=100,expires_at=130,amount_minor=500,currency='GBP',provider='demo',demo=True)
        d.update(changes)
        message=':'.join(['fpp-donation-v1',C]+[str(v) if k!='demo' else '1' for k,v in d.items()])
        d['signature']=hmac.new(hashlib.sha256(I[2].encode()).hexdigest().encode(),message.encode(),hashlib.sha256).hexdigest()
        return d
    def test_valid_and_duplicate(self):
        d=self.payload(); seen={}; self.assertTrue(r.accept_donation(I,C,d,seen,100)); self.assertFalse(r.accept_donation(I,C,d,seen,101))
    def test_expired(self): self.assertFalse(r.accept_donation(I,C,self.payload(),{},130))
    def test_wrong_controller(self): self.assertFalse(r.accept_donation(I,C,self.payload(controller_uuid=str(uuid.uuid4())),{},100))
    def test_tampered(self):
        d=self.payload(); d['amount_minor']=1000; self.assertFalse(r.accept_donation(I,C,d,{},100))
    def test_non_demo(self): self.assertFalse(r.accept_donation(I,C,self.payload(demo=False),{},100))
    def test_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            d=self.payload(); self.assertTrue(r.accept_donation(I,C,d,ReplayLedger(Path(directory),I),100)); self.assertFalse(r.accept_donation(I,C,d,ReplayLedger(Path(directory),I),101))
if __name__=='__main__': unittest.main()
