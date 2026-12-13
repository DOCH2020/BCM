"""First-run setup adapter. Umbrel auth plus a per-install setup password."""
import hmac
import json
from pathlib import Path
from urllib.parse import urlsplit

import miner_latency
import peer_sync
from common import configure_once, load_settings, load_node_settings, save_node_settings, node_rpc


def create_handler(dashboard, settings_dir, password, configure=configure_once):
    if not isinstance(password, str) or len(password) < 32:
        raise ValueError('A per-install setup password is required.')
    assets = Path(__file__).parent

    class Handler(dashboard.Handler):
        def send_json(self, status, value):
            payload = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/setup/status':
                self.send_json(200, {'configured': load_settings(settings_dir) is not None})
                return
            if path == '/miner/telemetry':
                self.send_json(200, miner_latency.load(settings_dir))
                return
            if path == '/node/settings':
                preferences = load_node_settings(settings_dir)
                try:
                    chain = node_rpc('getblockchaininfo')
                    active = {'pruned': chain.get('pruned'), 'prune_mib': chain.get('prune_target_size', 0) // 1048576}
                except Exception:
                    active = None
                self.send_json(200, {'configured': preferences is not None, 'saved': preferences,
                                     'active': active})
                return
            if path == '/node/peers':
                self.send_json(200, peer_sync.status(settings_dir))
                return
            setup_files = {'/miner-settings': ('miner-settings.html', 'text/html; charset=utf-8'),
                           '/peer-settings': ('peer-settings.html', 'text/html; charset=utf-8'),
                           '/peer-settings.js': ('peer-settings.js', 'application/javascript'),
                           '/miner-settings.js': ('miner-settings.js', 'application/javascript'),
                           '/setup.js': ('setup.js', 'application/javascript'),
                           '/storage.js': ('storage.js', 'application/javascript'),
                           '/node-settings': ('node-settings.html', 'text/html; charset=utf-8'),
                           '/setup.css': ('setup.css', 'text/css')}
            mining_only = getattr(dashboard, 'MINING_ONLY', False)
            if (path == '/setup' and mining_only) or (
                path == '/' and not mining_only and load_settings(settings_dir) is None
            ):
                setup_files[path] = ('setup.html', 'text/html; charset=utf-8')
            if path in setup_files:
                name, mime = setup_files[path]
                payload = (assets / name).read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(payload)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Content-Security-Policy',
                                 "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self'; frame-ancestors 'self'; form-action 'self'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(payload)
                return
            super().do_GET()

        def do_POST(self):
            route = urlsplit(self.path).path
            if route not in {'/setup', '/node/settings', '/node/peers', '/miner/telemetry'}:
                self.send_json(404, {'error': 'Not found.'})
                return
            origin = urlsplit(self.headers.get('Origin', ''))
            if origin.scheme not in {'http', 'https'} or origin.netloc != self.headers.get('Host'):
                self.send_json(403, {'error': 'Open setup from this app in Umbrel.'})
                return
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                self.send_json(415, {'error': 'JSON is required.'})
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                size = 0
            if size < 1 or size > 8192 or self.headers.get('Transfer-Encoding'):
                self.send_json(413, {'error': 'Invalid request size.'})
                return
            try:
                request = json.loads(self.rfile.read(size))
                supplied = request.get('password', '')
                if not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode(), password.encode()):
                    self.send_json(403, {'error': 'The setup password is incorrect.'})
                    return
                if route == '/miner/telemetry':
                    saved = miner_latency.save(settings_dir, request)
                    self.send_json(200, {'saved': saved, 'message': 'Saved. Readings refresh automatically within 20 seconds.'})
                    return
                if route == '/node/peers':
                    saved = peer_sync.save(settings_dir, request.get('enabled'), request.get('peers'), request.get('automatic', True))
                    self.send_json(200, {'saved': saved, 'message': 'Saved. Peer assistance updates within 20 seconds and survives app restarts.'})
                    return
                if route == '/node/settings':
                    preferences = save_node_settings(settings_dir, request.get('prune_mib'), node_rpc)
                    self.send_json(200, {'saved': preferences,
                        'message': 'Saved. The node uses this choice on its next start. Restart the app in Umbrel to apply a change to a running node.'})
                    return
                settings = configure(settings_dir, request.get('address', ''))
                dashboard.PAYOUT = settings['payout']
            except FileExistsError:
                self.send_json(409, {'error': 'Setup is already complete. The payout was not changed.'})
                return
            except (ValueError, TypeError, AttributeError, UnicodeError) as error:
                self.send_json(400, {'error': str(error) if route in {'/node/settings', '/node/peers', '/miner/telemetry'} else 'Enter a valid BTC receiving address.'})
                return
            except Exception:
                self.send_json(503, {'error': 'The BTC node or settings storage is not ready. Try again shortly.'})
                return
            self.send_json(201, {'configured': True})

    return Handler
