"""Verify the share fast path without changing consensus or payout policy."""
import unittest
import test_zero_fee_engine as fixtures
from bcm import btc_solo_builder as B
from bcm.btc_transport import Payout


class FastPathTests(unittest.TestCase):
    def test_candidate_bytes_match_full_serialization(self):
        template=fixtures.BtcBuilderTests().template()
        job=B.prepare(template,Payout('btc','miner','51','fee','52'))
        found={}
        for nonce in range(100):
            full,proof=B.assemble(job,bytes(4),bytes(8),100,nonce,now=100)
            fast,checked=B.assemble(job,bytes(4),bytes(8),100,nonce,now=100,candidate_only=True)
            self.assertEqual(checked,proof)
            self.assertEqual(fast,full if proof['candidate'] else b'')
            found[proof['candidate']]=True
            if len(found)==2:break
        self.assertEqual(set(found),{True,False})

    def test_pruning_default_and_local_block_notifications(self):
        from common import DEFAULT_PRUNE_MIB
        from run import node_arguments
        self.assertEqual(DEFAULT_PRUNE_MIB,10240)
        args=node_arguments(DEFAULT_PRUNE_MIB)
        self.assertIn('-prune=10240',args)
        self.assertIn('-zmqpubhashblock=tcp://127.0.0.1:28338',args)
        self.assertIn('-disablewallet=1',args)
        self.assertFalse(any('datum' in a or 'service-mode' in a for a in args))
