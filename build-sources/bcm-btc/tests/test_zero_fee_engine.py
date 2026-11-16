import struct,time,unittest
from bcm import btc_solo_builder as B
from bcm.btc_transport import Payout

class BtcBuilderTests(unittest.TestCase):
    def template(self):
        return dict(height=1000,coinbasevalue=10101,transactions=[],bits='207fffff',target=f'{B.target(0x207fffff):064x}',previousblockhash='11'*32,curtime=100,mintime=90,version=0x20000000,vbrequired=0,weightlimit=4000000,rules=['csv','!segwit','taproot'],default_witness_commitment=(b'\x6a\x24\xaa\x21\xa9\xed'+B.h(bytes(64))).hex())

    def test_coinbase_split_and_witness(self):
        t=self.template();j=B.prepare(t,Payout('btc','miner','51','fee','52'))
        block,_=B.assemble(j,bytes(4),bytes(8),100,0,now=100)
        _,outs,witness=B.parse_transaction(block[81:])
        self.assertTrue(witness)
        self.assertEqual(outs,[(10101,b'\x51'),(0,bytes.fromhex(t['default_witness_commitment']))])

    def test_unknown_consensus_rules_and_bad_commitments_fail_closed(self):
        t=self.template();a=Payout('btc','miner','51','fee','52')
        for bad in [dict(t,rules=['!unknown']),dict(t,default_witness_commitment='00'),dict(t,vbrequired=1),dict(t,weightlimit=1),dict(t,default_oracle_commitment='00')]:
            with self.assertRaises(ValueError):B.prepare(bad,a)
        with self.assertRaises(ValueError):B.prepare(t,Payout('dgb','miner','51','fee','52'))

    def test_fork_specific_rules_fail_closed(self):
        for rule in ['reduced_data', '!reduced_data']:
            t=self.template();t['rules'] += [rule]
            with self.assertRaises(ValueError):B.prepare(t,Payout('btc','miner','51','fee','52'))

    def test_large_post_quantum_witness_bytes_preserved(self):
        # A generic v2 witness output and a large witness stack: no signature stripping.
        stripped=struct.pack('<I',2)+b'\x01'+bytes(32)+bytes(4)+b'\x00'+b'\xff'*4+b'\x01'+struct.pack('<Q',100)+B.field(b'\x52\x20'+bytes(32))+bytes(4)
        raw=stripped[:4]+b'\x00\x01'+stripped[4:-4]+b'\x01'+B.field(b'P'*3309)+stripped[-4:]
        t=self.template();t['transactions']=[{'data':raw.hex(),'txid':B.h(stripped)[::-1].hex(),'hash':B.h(raw)[::-1].hex(),'weight':len(stripped)*3+len(raw)}]
        t['default_witness_commitment']=(b'\x6a\x24\xaa\x21\xa9\xed'+B.h(B.merkle([bytes(32),B.h(raw)])+bytes(32))).hex()
        j=B.prepare(t,Payout('btc','miner','51','fee','52'))
        block,_=B.assemble(j,bytes(4),bytes(8),100,0,now=100)
        self.assertTrue(block.endswith(raw))
        bad=dict(t,transactions=[dict(t['transactions'][0],weight=1)])
        with self.assertRaises(ValueError):B.prepare(bad,Payout('btc','miner','51','fee','52'))

class BtcReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_unknown_job_rejected_and_clean_refresh_is_rate_limited(self):
        import asyncio,collections,tempfile
        from bcm.btc_solo_runtime import Runtime
        with tempfile.TemporaryDirectory() as folder:
            r=Runtime({'state_dir':folder,'ports':{},'fees':{}},lambda *a:None)
            r.ready=True;r.observed=time.time();r.templates=(BtcBuilderTests().template(),)
            r.status=lambda:None;r.log=lambda e:None
            session=dict(auth=Payout('btc','miner','51','fee','52'),username='miner.rig',worker='rig',address='miner',profile='high',en=bytes(4),difficulty=1.,accepted=0,rejected=0,jobs=collections.OrderedDict(),interval_shares=0)
            sent=[]
            async def send(s,m):sent.extend(m)
            r.send=send
            await r.issue(session);sent.clear()
            ok,reason=await r.submit(session,['miner.rig','old-job','00'*8,'00000064','00000000'])
            self.assertFalse(ok);self.assertEqual(reason,'unknown_job')
            await session['issue_task']
            self.assertTrue(next(m for m in sent if m['method']=='mining.notify')['params'][-1])
            self.assertEqual(session['accepted'],0);self.assertEqual(r.db.execute('SELECT count(*) FROM candidates').fetchone()[0],0)
            sent.clear()
            await r.submit(session,['miner.rig','old-job','00'*8,'00000064','00000001'])
            await asyncio.sleep(.01);self.assertEqual(sent,[])
            r.db.close()

    async def test_later_sync_loss_closes_the_gate(self):
        import tempfile
        from bcm.btc_solo_runtime import Runtime
        synced=True
        def backend(coin,method,params):
            self.assertEqual(coin,'btc')
            if method=='getblockchaininfo':return {'chain':'regtest','blocks':999,'headers':999,'initialblockdownload':not synced}
            if method=='getblocktemplate':return BtcBuilderTests().template()
            if method=='getconnectioncount':return 1
            if method=='getnetworkhashps':return 1
            raise AssertionError(method)
        with tempfile.TemporaryDirectory() as folder:
            r=Runtime({'network':'regtest','state_dir':folder,'ports':{},'fees':{'btc':{'address':'fixture','script':'51'}}},backend)
            await r.tick();self.assertTrue(r.ready)
            synced=False;r.last_sync_check=time.time()-16
            await r.tick();self.assertFalse(r.ready);self.assertEqual(r.last_sync_check,0)
            if r.metrics_task:await r.metrics_task
            r.db.close()

if __name__=='__main__':unittest.main()
