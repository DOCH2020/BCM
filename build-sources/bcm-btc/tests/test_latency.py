import sys,json,io,tempfile,time,unittest
from pathlib import Path
sys.path.insert(0,'packaging/umbrel/bcm-btc/src/runtime')
import miner_latency as m
class Fake:
 def __init__(self,data):self.data=data
 def open(self,*a,**k):return io.BytesIO(json.dumps(self.data).encode())
class LatencyTests(unittest.TestCase):
 def test_host_pool_worker_and_freshness(self):
  user='btcAddress.Worker';source={'host':'192.168.1.37','kind':'harlo'}
  rows={'pools':[{'host':'umbrel.local','port':3338,'user':user,'connected':True,'latency_ms':25},{'host':'other.pool','port':3338,'user':'btcAddress.Other','connected':True,'latency_ms':700}]}
  r=m.read_source(source,{'umbrel.local'},Fake(rows));self.assertEqual(list(r),[user]);self.assertEqual(r[user]['latency_ms'],25)
  with tempfile.TemporaryDirectory() as d:
   c=m.Collector(d);c.samples=r;w=[{'name':user},{'name':'other.Worker'}];c.attach(w);self.assertEqual(w[0]['latency_ms'],25);self.assertIsNone(w[1]['latency_ms']);c.samples[user]['latency_at']=time.time()-31;c.attach(w);self.assertIsNone(w[0]['latency_ms'])
 def test_axeos_fallback_invalid_and_disconnected(self):
  source={'host':'192.168.1.85','kind':'axeos'};d={'stratumURL':'umbrel.local','stratumPort':3338,'stratumUser':'address.Luk','responseTime':84.18,'isUsingFallbackStratum':False}
  self.assertEqual(m.read_source(source,{'umbrel.local'},Fake(d))['address.Luk']['latency_ms'],84.18)
  for change in [{'isUsingFallbackStratum':True},{'responseTime':-1},{'responseTime':True},{'stratumPort':3334},{'stratumURL':'remote.pool'}]:
   self.assertEqual(m.read_source(source,{'umbrel.local'},Fake(dict(d,**change))),{})
 def test_settings_and_address_validation(self):
  with tempfile.TemporaryDirectory() as d:
   value={'sources':[{'host':'192.168.1.37','kind':'harlo'}],'pool_hosts':['umbrel.local']};self.assertEqual(m.save(d,value),m.load(d))
  for host in ['127.0.0.1','169.254.1.1','8.8.8.8','10.0.0.1/path']:
   with self.assertRaises(ValueError):m.validate({'sources':[{'host':host,'kind':'harlo'}]})
 def test_conflicts(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as d:
   m.save(d,{'sources':[{'host':'192.168.1.37','kind':'harlo'},{'host':'192.168.1.38','kind':'harlo'}],'pool_hosts':['umbrel.local']});c=m.Collector(d)
   with patch.object(m,'read_source',return_value={'addr.Worker':{'latency_ms':25,'latency_at':time.time(),'latency_source':'Miner-reported pool response time'}}):c.refresh()
   workers=[{'name':'addr.Worker'}];c.attach(workers);self.assertIsNone(workers[0]['latency_ms']);self.assertIn('Multiple devices',workers[0]['latency_source'])
if __name__=='__main__':unittest.main()
