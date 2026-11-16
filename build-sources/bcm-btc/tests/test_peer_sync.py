import http.server
import json
import socket
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/runtime'))
import peer_sync as P


class PeerTests(unittest.TestCase):
    def test_settings_persist_and_migrate_without_losing_disable(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(P.load(directory)['automatic'])
            Path(directory, 'peers.json').write_text(json.dumps({'schema': 1, 'enabled': False, 'peers': ['8.8.8.8:8333']}))
            self.assertFalse(P.load(directory)['enabled'])
            expected = P.save(directory, True, ['8.8.8.8:8333'], False)
            self.assertEqual(P.load(directory), expected)
            for peer in ['127.0.0.1:80', '192.168.1.1:80', '169.254.169.254:80',
                         '224.0.0.1:80', '0.0.0.0:80', '::1:80', 'example.org:8333',
                         '8.8.8.8:0', '8.8.8.8:65536', '8.8.8.8:8333;id']:
                with self.subTest(peer=peer), self.assertRaises(ValueError):
                    P.save(directory, True, [peer])
                self.assertEqual(P.load(directory), expected)
            for enabled, peers, auto in [(1, [], True), (True, [], 1), (True, ['8.8.8.8:8333'] * 8, True)]:
                with self.assertRaises(ValueError): P.validate(enabled, peers, auto)

    def fixture(self, directory, profile=None):
        profile = dict(P.PROFILE if profile is None else profile)
        chain = dict(chain='main', blocks=100, initialblockdownload=True)
        added, peers, mutations = {'9.9.9.9:8333'}, [], []
        def rpc(method, *args):
            if method == 'getblockchaininfo': return chain
            if method == 'getblockhash': return profile['genesis'] if args[0] == 0 else profile.get('fork_hash')
            if method == 'getpeerinfo': return peers
            if method == 'getaddednodeinfo': return [{'addednode': p} for p in added]
            if method == 'addnode':
                mutations.append(args)
                (added.add if args[1] == 'add' else added.remove)(args[0])
                return None
            if method == 'disconnectnode':
                mutations.append(('disconnect', args[0]))
                return None
            self.fail('Unexpected RPC: ' + method)
        return profile, chain, added, peers, mutations, rpc

    def test_automatic_discovery_is_bounded_and_retry_rotation_keeps_live_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks, discovery_calls = [0], []
            candidates = ['8.8.8.' + str(i) + ':' + str(profile['port']) for i in range(1, 17)]
            def discover(p):
                discovery_calls.append(p['dns_seeds']); return candidates
            manager = P.PeerManager(directory, rpc, profile, discover, lambda: ticks[0])
            manager.step(); self.assertEqual(len(manager.managed), 4)
            first = set(manager.managed)
            ticks[0] = 20; manager.step(); self.assertEqual(len(discovery_calls), 1)
            live = next(iter(first)); peers.append({'addr': live, 'inflight': [101], 'bytesrecv_per_msg': {'block': 123400}})
            ticks[0] = 301; manager.step()
            self.assertIn(live, manager.managed)
            self.assertEqual(len(manager.managed), 4)
            self.assertTrue(manager.managed - first)
            self.assertIn('9.9.9.9:8333', added)
            # Owner addresses take precedence and automatic hints fit the total cap.
            P.save(directory, True, ['1.1.1.' + str(i) + ':8333' for i in range(1, 8)])
            ticks[0] = 320; manager.step(); self.assertEqual(len(manager.managed), 7)
            self.assertTrue(all(p.startswith('1.1.1.') for p in manager.managed))
            P.save(directory, False, []); manager.step()
            self.assertEqual(added, {'9.9.9.9:8333'})
            self.assertEqual(manager.snapshot['state'], 'Disabled')

    def test_idle_automatic_manual_connections_are_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks = [0]
            candidates = ['8.8.8.' + str(i) + ':8333' for i in range(1, 17)]
            manager = P.PeerManager(directory, rpc, profile, lambda _: candidates, lambda: ticks[0])
            manager.step(); first = set(manager.managed)
            peers.extend({'addr': p, 'connection_type': 'manual', 'inflight': [], 'bytesrecv_per_msg': {'block': 20000}} for p in first)
            ticks[0] = 20; manager.step()
            ticks[0] = 400; manager.step()
            self.assertTrue(first.isdisjoint(manager.managed))
            self.assertEqual({args[1] for args in mutations if args[0] == 'disconnect'}, first)
            self.assertIn('9.9.9.9:8333', added)

    def test_network_ibd_identity_and_shared_history_gates(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            P.save(directory, True, ['8.8.8.8:8333'], False)
            manager = P.PeerManager(directory, rpc, profile)
            manager.step(); self.assertIn('8.8.8.8:8333', added)
            chain['initialblockdownload'] = False; manager.step()
            self.assertEqual(added, {'9.9.9.9:8333'})
            chain.update(initialblockdownload=True, chain='regtest'); manager.step()
            self.assertEqual(added, {'9.9.9.9:8333'})
            chain['chain'] = 'main'
            bad_rpc = lambda method, *args: 'wrong-genesis' if method == 'getblockhash' else rpc(method, *args)
            P.PeerManager(directory, bad_rpc, profile).step()
            self.assertEqual(added, {'9.9.9.9:8333'})
            profile['history_end'] = 100
            P.PeerManager(directory, rpc, profile).step()
            self.assertEqual(added, {'9.9.9.9:8333'})
            profile.pop('history_end'); profile.update(fork_height=100, fork_hash='expected-fork')
            wrong_fork = lambda method, *args: ('wrong-fork' if args[0] else profile['genesis']) if method == 'getblockhash' else rpc(method, *args)
            P.PeerManager(directory, wrong_fork, profile).step()
            self.assertEqual(added, {'9.9.9.9:8333'})

    def test_seed_lookup_uses_only_profile_sources_and_filters_private_answers(self):
        called = []
        def resolve(host, port, family, kind):
            called.append((host, port))
            return [(family, kind, 6, '', (ip, port)) for ip in ['127.0.0.1', '192.168.1.1', '224.0.0.1', '8.8.8.8', '8.8.8.8']]
        found = P.discover(P.PROFILE, resolve)
        self.assertEqual(found, ['8.8.8.8:' + str(P.PROFILE['port'])])
        self.assertTrue(all(host in P.PROFILE['dns_seeds'] and port == P.PROFILE['port'] for host, port in called))
        self.assertLessEqual(len(called), 3)

    def test_progress_is_measured_and_not_a_completion_forecast(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            now = [0]; P.save(directory, False, [])
            manager = P.PeerManager(directory, rpc, profile, clock=lambda: now[0])
            manager.step(); self.assertIsNone(manager.snapshot['blocks_per_second'])
            now[0] = 20; chain['blocks'] = 120; manager.step()
            self.assertEqual(manager.snapshot['blocks_per_second'], 1)
            now[0] = 40; chain['blocks'] = 90; manager.step()
            self.assertEqual(manager.snapshot['blocks_per_second'], 0)

    def test_pending_requests_do_not_mask_a_stall_or_block_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks=[0];calls=[]
            peers.extend({'id':n,'addr':f'9.0.0.{n}:8333','inflight':[101+n],
                          'bytesrecv_per_msg':{'block':1000,'headers':10}} for n in range(1,9))
            def discovery(_):calls.append(ticks[0]);return [f'8.8.4.{n}:8333' for n in range(1,17)]
            manager=P.PeerManager(directory,rpc,profile,discovery,lambda:ticks[0])
            manager.step();self.assertFalse(calls)
            ticks[0]=119;manager.step();self.assertFalse(manager.snapshot['stalled'])
            # Headers / keepalives are not delivered block data.
            for peer in peers:peer['bytesrecv_per_msg']['headers']+=50000
            ticks[0]=120;manager.step()
            self.assertTrue(manager.snapshot['stalled'])
            self.assertEqual(manager.snapshot['pending_request_peers'],8)
            self.assertEqual(manager.snapshot['recent_block_sources'],0)
            self.assertEqual(len(manager.managed),4);self.assertEqual(calls,[120])
            ticks[0]=140;manager.step();self.assertEqual(calls,[120])
            self.assertFalse(any(a[0]=='disconnect' for a in mutations))
            self.assertIn('9.9.9.9:8333',added)

    def test_real_block_delivery_and_height_progress_clear_stall(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks=[0];peers.append({'id':1,'addr':'8.8.8.8:8333','inflight':[101],
                                    'bytesrecv_per_msg':{'block':1000}})
            manager=P.PeerManager(directory,rpc,profile,lambda _:[],lambda:ticks[0])
            manager.step();ticks[0]=120;manager.step();self.assertTrue(manager.snapshot['stalled'])
            ticks[0]=140;peers[0]['bytesrecv_per_msg']['block']+=50000;manager.step()
            self.assertEqual(manager.snapshot['recent_block_sources'],1);self.assertFalse(manager.snapshot['stalled'])
            ticks[0]=260;chain['blocks']+=1;manager.step();self.assertFalse(manager.snapshot['stalled'])
            self.assertEqual(manager.snapshot['recent_block_sources'],0)
            ticks[0]=280;peers.clear();manager.step();self.assertEqual(manager.snapshot['recent_block_sources'],0)

    def test_stall_recovery_respects_cutoff_and_owner_disabled_automatic(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks=[0];calls=[];profile['history_end']=101
            peers.extend({'addr':f'9.0.0.{n}:8333','inflight':[102]} for n in range(1,9))
            manager=P.PeerManager(directory,rpc,profile,lambda _:calls.append(1) or ['8.8.8.8:8333'],lambda:ticks[0])
            manager.step();ticks[0]=120;chain['blocks']=101;manager.step()
            self.assertFalse(manager.snapshot['eligible']);self.assertFalse(calls)
            chain['blocks']=100;P.save(directory,True,[],False);manager.step()
            ticks[0]=300;manager.step();self.assertFalse(calls);self.assertFalse(manager.managed)
            self.assertNotIn('retrying',manager.snapshot['state'])

    def test_later_block_traffic_does_not_mask_validation_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks=[0];calls=[]
            peers.extend({'id':n,'addr':f'9.0.0.{n}:8333','inflight':[101+n],
                          'bytesrecv_per_msg':{'block':1000}} for n in range(1,9))
            manager=P.PeerManager(directory,rpc,profile,
                lambda _: calls.append(ticks[0]) or [f'8.8.4.{n}:8333' for n in range(1,17)],lambda:ticks[0])
            manager.step()
            for tick in [20,60,119]:
                ticks[0]=tick;peers[0]['bytesrecv_per_msg']['block']+=10000;manager.step()
                self.assertFalse(calls)
            ticks[0]=120;manager.step()
            self.assertTrue(manager.snapshot['validation_stalled'])
            self.assertFalse(manager.snapshot['stalled'])
            self.assertEqual(calls,[120]);self.assertEqual(len(manager.managed),4)
            ticks[0]=140;manager.step();self.assertEqual(calls,[120])
            chain['blocks']+=1;ticks[0]=160;manager.step()
            self.assertFalse(manager.snapshot['validation_stalled'])
            self.assertFalse(any(a[0]=='disconnect' for a in mutations))

    def test_validation_gap_assistance_respects_preferences_and_cutoff(self):
        with tempfile.TemporaryDirectory() as directory:
            profile, chain, added, peers, mutations, rpc = self.fixture(directory)
            ticks=[0];calls=[]
            peers.extend({'id':n,'addr':f'9.0.0.{n}:8333','inflight':[101+n],
                          'bytesrecv_per_msg':{'block':1000}} for n in range(1,9))
            manager=P.PeerManager(directory,rpc,profile,lambda _:calls.append(1) or [],lambda:ticks[0])
            P.save(directory,True,[],False);manager.step()
            ticks[0]=140;peers[0]['bytesrecv_per_msg']['block']+=10000;manager.step()
            self.assertFalse(calls)
            P.save(directory,True,[],True);profile['history_end']=100
            ticks[0]=160;manager.step();self.assertFalse(calls)
            self.assertFalse(manager.snapshot['eligible'])

    def test_old_status_is_not_presented_as_live(self):
        import time
        old = P.MANAGER
        try:
            with tempfile.TemporaryDirectory() as directory:
                P.MANAGER = types.SimpleNamespace(snapshot={'observed_at': time.time() - 120})
                self.assertIsNone(P.status(directory)['active'])
        finally:
            P.MANAGER = old

    def test_peer_http_auth_origin_persistence_and_cached_status(self):
        from setup_server import create_handler
        password = 'synthetic-test-password-never-production'
        with tempfile.TemporaryDirectory() as directory:
            app = types.SimpleNamespace(Handler=http.server.BaseHTTPRequestHandler)
            handler = create_handler(app, directory, password)
            server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
            worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
            origin = 'http://127.0.0.1:' + str(server.server_port)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def post(data, source=origin):
                req = urllib.request.Request(origin + '/node/peers', data=json.dumps(data).encode(), headers={'Content-Type': 'application/json', 'Origin': source})
                try:
                    with opener.open(req, timeout=3) as response: return response.status
                except urllib.error.HTTPError as error:
                    with error: return error.code
            try:
                request = dict(password=password, enabled=True, automatic=False, peers=['8.8.8.8:8333'])
                self.assertEqual(post(request, 'http://other.test'), 403)
                self.assertEqual(post(dict(request, password='wrong')), 403)
                self.assertEqual(post(dict(request, peers=['127.0.0.1:80'])), 400)
                self.assertEqual(post(request), 200)
                self.assertFalse(P.load(directory)['automatic'])
                with opener.open(origin + '/node/peers', timeout=3) as response:
                    self.assertEqual(json.load(response)['saved']['peers'], ['8.8.8.8:8333'])
                with opener.open(origin + '/peer-settings', timeout=3) as response:
                    self.assertIn(b'peer-automatic', response.read())
            finally:
                server.shutdown(); server.server_close(); worker.join(timeout=3)


if __name__ == '__main__': unittest.main()
