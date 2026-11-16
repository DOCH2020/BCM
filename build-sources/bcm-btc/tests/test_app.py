import importlib.util
import json
import sys
import tempfile
import time
import unittest
import threading
import urllib.request
import urllib.error
import sqlite3
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC / 'runtime'))
from common import GENESIS, configure_once, load_settings, chain_ready, load_node_settings, save_node_settings, validate_prune


class SetupTests(unittest.TestCase):
    def rpc(self, method, *args):
        if method == 'getblockhash':
            return GENESIS if args[0]==0 else '0000000000000000003ea74f4dafdda7ed4e02c4c1ccb9768e0ca4f9e1a35159'
        if method == 'validateaddress':
            return {'isvalid': args[0] == 'SyntheticBtcOwnerAddress123456'}
        return {'chain':'main','blocks':975000,'headers':975000,'initialblockdownload':False}

    def test_setup_rejects_invalid_and_never_overwrites_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                configure_once(folder, 'invalid', self.rpc)
            self.assertIsNone(load_settings(folder))
            saved = configure_once(folder, 'SyntheticBtcOwnerAddress123456', self.rpc)
            self.assertEqual(saved['fee_percent'], 0)
            with self.assertRaises(FileExistsError):
                configure_once(folder, 'DifferentOwnerAddress123456', self.rpc)
            self.assertEqual(load_settings(folder), saved)

    def test_wrong_chain_and_initial_sync_remain_gated(self):
        self.assertIsNotNone(chain_ready(self.rpc))
        self.assertIsNone(chain_ready(lambda method,*args: 'wrong-genesis' if method=='getblockhash' else self.rpc(method,*args)))
        self.assertIsNone(chain_ready(lambda method,*args: dict(self.rpc(method,*args), initialblockdownload=True) if method=='getblockchaininfo' else self.rpc(method,*args)))


class PruneTests(unittest.TestCase):
    def test_targets_persist_and_reach_the_node_command_line(self):
        from run import node_arguments
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(load_node_settings(folder))
            for target in [0, 550, 2048, 10240]:
                save_node_settings(folder,target,lambda *_: {'pruned':False})
                self.assertEqual(load_node_settings(folder)['prune_mib'],target)
                self.assertIn('-prune='+str(target),node_arguments(target))
            for invalid in [True, -1, 1, 549, 550.5, '2048', None, 2**63]:
                with self.assertRaises(ValueError): validate_prune(invalid)
            self.assertEqual(load_node_settings(folder)['prune_mib'],10240)

    def test_upgrade_keeps_old_target_and_no_automatic_archive_rebuild(self):
        with tempfile.TemporaryDirectory() as folder:
            configure_once(folder,'SyntheticBtcOwnerAddress123456',SetupTests().rpc)
            self.assertEqual(load_node_settings(folder)['prune_mib'],10240)
            save_node_settings(folder,4096,lambda *_: {'pruned':True,'pruneheight':1000})
            with self.assertRaises(ValueError):
                save_node_settings(folder,0,lambda *_: {'pruned':True,'pruneheight':1000})
            self.assertEqual(load_node_settings(folder)['prune_mib'],4096)
            self.assertEqual(load_settings(folder)['payout'],'SyntheticBtcOwnerAddress123456')


class TelemetryTests(unittest.TestCase):
    def test_initial_sync_keeps_metrics_before_fork_checkpoint(self):
        spec=importlib.util.spec_from_file_location('btc_initial_sync_dashboard',SRC/'dashboard/server.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);app.POOL,app.TELEMETRY,app.SETTINGS,app.NODE=root/'pool',root/'telemetry',root/'settings',root
            calls=[]
            def rpc(method,*args):
                calls.append((method,args))
                if method=='getblockchaininfo':return dict(chain='main',blocks=112371,headers=975000,initialblockdownload=True,bestblockhash='a'*64,difficulty=100,verificationprogress=.001)
                if method=='getnetworkinfo':return {'connections':8}
                if method=='getnetworkhashps':return 1000
                if method=='getblockhash':return GENESIS
                raise ValueError('Unavailable height or template during initial sync')
            app.node_rpc=rpc;app.CACHE=app.collect();data=app.snapshot()
            self.assertTrue(data['fresh']);self.assertEqual(data['node']['blocks'],112371);self.assertEqual(data['node']['headers'],975000);self.assertEqual(data['node']['connections'],8);self.assertTrue(data['node']['ibd']);self.assertTrue(data['node']['fork_verified']);self.assertFalse(data['mining_ready']);self.assertFalse(any(method in {'getblocktemplate'} for method,args in calls))


    def test_unverifiable_accepted_candidate_does_not_become_a_false_zero_count(self):
        spec = importlib.util.spec_from_file_location('btc_candidate_dashboard', SRC/'dashboard/server.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            app.POOL, app.TELEMETRY, app.SETTINGS, app.NODE = root/'pool',root/'telemetry',root/'settings',root
            app.POOL.mkdir()
            now = time.time()
            (app.POOL/'status.json').write_text(json.dumps(dict(generated_at=now,source_at=now,gate_ready=True)))
            db = sqlite3.connect(app.POOL/'candidates.sqlite3')
            db.execute('CREATE TABLE candidates(hash TEXT,height INTEGER,created REAL,result TEXT,payout TEXT)')
            db.execute('INSERT INTO candidates VALUES(?,?,?,?,?)',('a'*64,100,now-1,'null',json.dumps({'address':'OwnerAddress12345','worker':'rig'})))
            db.commit()
            db.close()
            def rpc(method,*args):
                if method=='getblockchaininfo': return dict(chain='main',blocks=100,headers=100,initialblockdownload=False,bestblockhash='b'*64,difficulty=100,verificationprogress=1)
                if method=='getblockhash': return GENESIS
                if method=='getnetworkinfo': return {'connections':8}
                if method=='getblocktemplate': return dict(height=101,previousblockhash='b'*64,coinbasevalue=5000)
                if method=='getnetworkhashps': return 1000
                raise ValueError('Header temporarily unavailable')
            app.node_rpc = rpc
            app.CACHE = app.collect()
            self.assertFalse(app.CACHE['candidate_history_complete'])
            self.assertIsNone(app.snapshot()['ledger_confirmed_blocks'])

    def test_incremental_ingestion_scope_rate_and_all_share_totals(self):
        spec = importlib.util.spec_from_file_location('btc_app_dashboard', SRC/'dashboard/server.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            app.POOL, app.TELEMETRY = root/'pool', root/'telemetry'
            app.POOL.mkdir()
            now = time.time()
            events = [dict(event='share',at=now-5,address=address,worker='rig',accepted=accepted,
                           difficulty=work,share_difficulty_network=proof,reason=None)
                      for address,accepted,work,proof in [('OwnerAAddress12345',True,1000,500),
                          ('OwnerAAddress12345',True,2000,2e6),('OwnerBAddress12345',False,3000,100)]]
            log = app.POOL/'shares.jsonl'
            log.write_text(''.join(json.dumps(event)+'\n' for event in events))
            db = app.database()
            app.ingest(db)
            app.ingest(db)
            self.assertEqual(db.execute('SELECT count(*) FROM shares').fetchone()[0], 3)
            db.close()
            app.CACHE = dict(generated_at=now,pool_fresh=True,candidates=[],candidate_history_complete=True)
            pool = app.snapshot()
            owner = app.snapshot('OwnerAAddress12345')
            self.assertEqual(pool['windows']['900']['accepted'], 2)
            self.assertEqual(pool['windows']['900']['rejected'], 1)
            self.assertAlmostEqual(pool['pool_hashrate'], 3000*2**32/900)
            self.assertEqual(owner['windows']['900']['rejected'], 0)
            self.assertEqual(owner['record_share']['proof_difficulty'], 2e6)
            self.assertEqual(len(owner['display_shares']), 2)  # UI filter never alters totals.


class SetupHTTPTests(unittest.TestCase):
    def test_setup_requires_same_origin_password_and_is_first_owner_only(self):
        from setup_server import create_handler
        spec = importlib.util.spec_from_file_location('btc_http_dashboard', SRC/'dashboard/server.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        password = 'synthetic-test-password-never-a-production-secret'
        with tempfile.TemporaryDirectory() as folder:
            handler = create_handler(app, folder, password,
                configure=lambda directory,address: configure_once(directory,address,SetupTests().rpc))
            http = app.ThreadingHTTPServer(('127.0.0.1',0),handler)
            worker = threading.Thread(target=http.serve_forever,daemon=True)
            worker.start()
            origin = 'http://127.0.0.1:'+str(http.server_port)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def post(value, supplied_origin=origin, path='/setup'):
                request = urllib.request.Request(origin+path,data=json.dumps(value).encode(),
                    headers={'Content-Type':'application/json','Origin':supplied_origin})
                try:
                    with opener.open(request,timeout=3) as response:
                        return response.status
                except urllib.error.HTTPError as error:
                    with error:
                        return error.code
            try:
                peers = {'enabled': True, 'peers': ['8.8.8.8:8333'], 'password': password}
                self.assertEqual(post(dict(peers, password='wrong'),path='/node/peers'),403)
                self.assertEqual(post(peers,'http://other.test',path='/node/peers'),403)
                self.assertEqual(post(dict(peers,peers=['127.0.0.1:80']),path='/node/peers'),400)
                self.assertEqual(post(peers,path='/node/peers'),200)
                from peer_sync import load as load_peers
                self.assertEqual(load_peers(folder)['peers'],['8.8.8.8:8333'])
                self.assertEqual(post({'prune_mib':2048,'password':'wrong'},path='/node/settings'),403)
                self.assertEqual(post({'prune_mib':549,'password':password},path='/node/settings'),400)
                self.assertEqual(post({'prune_mib':10240,'password':password},path='/node/settings'),200)
                self.assertEqual(load_node_settings(folder)['prune_mib'],10240)
                self.assertEqual(post({'address':'SyntheticBtcOwnerAddress123456','password':password},'http://other.test'),403)
                self.assertEqual(post({'address':'SyntheticBtcOwnerAddress123456','password':'wrong'}),403)
                self.assertEqual(post({'address':'invalid','password':password}),400)
                self.assertEqual(post({'address':'SyntheticBtcOwnerAddress123456','password':password}),201)
                self.assertEqual(post({'address':'SyntheticBtcOwnerAddress123456','password':password}),409)
                with opener.open(origin+'/',timeout=3) as response:
                    self.assertIn(b'BTC',response.read())
            finally:
                http.shutdown()
                http.server_close()
                worker.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
