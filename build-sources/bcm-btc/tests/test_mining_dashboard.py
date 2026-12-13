from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

import server
from setup_server import create_handler


class MiningDashboardTests(unittest.TestCase):
    def test_mining_only_home_uses_the_dashboard_and_its_assets(self):
        with TemporaryDirectory() as folder, patch.object(server, 'MINING_ONLY', True), \
                patch.object(server, 'SETTINGS', Path(folder)), \
                patch.dict('os.environ', {'BTC_STRATUM_PORT': '3339', 'BTC_STRATUM_HIGH_PORT': '4339'}):
            handler = create_handler(server, Path(folder), 'fixture-' * 5)
            with server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as httpd:
                thread = Thread(target=httpd.serve_forever, daemon=True)
                thread.start()
                self.addCleanup(thread.join, 2)
                try:
                    base = f'http://127.0.0.1:{httpd.server_port}'
                    with urlopen(base) as response:
                        html = response.read().decode()
                    for text in ('Miner dashboard', 'Block Smasher', 'Recent Share History',
                                 'Connect your ASIC', '/btc-coin.png', 'Set up mining',
                                 'data-stratum-port="3339"', ':4339'):
                        self.assertIn(text, html)
                    self.assertNotIn('Babel Tower Ascend', html)
                    with urlopen(base + '/setup') as response:
                        self.assertIn(b'Set up your SOLO pool', response.read())
                    with urlopen(base + '/btc-coin.png') as response:
                        self.assertEqual(response.read(8), b'\x89PNG\r\n\x1a\n')
                    for asset in ('index.html', 'babel.js', 'babel_core.js', 'babel.css'):
                        with self.assertRaises(HTTPError) as error:
                            urlopen(base + '/' + asset)
                        self.assertEqual(error.exception.code, 404)
                finally:
                    httpd.shutdown()

    def test_mining_only_records_shares_without_game_tables_or_fields(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            root.joinpath('shares.jsonl').write_text(json.dumps({
                'event': 'share', 'at': time.time(), 'address': 'OwnerAddress12345',
                'worker': 'rig', 'accepted': True, 'difficulty': 100, 'share_difficulty_network': 100,
            }) + '\n')
            with patch.multiple(server, MINING_ONLY=True, POOL=root, TELEMETRY=root,
                                CACHE={'generated_at': time.time(), 'pool_fresh': True}):
                with closing(server.database()) as db:
                    server.ingest(db)
                    self.assertEqual(db.execute('SELECT count(*) FROM shares').fetchone()[0], 1)
                    self.assertFalse(db.execute(
                        "SELECT name FROM sqlite_master WHERE name IN ('babel_records', 'babel_achievements')"
                    ).fetchall())
                self.assertNotIn('babel', server.snapshot())
