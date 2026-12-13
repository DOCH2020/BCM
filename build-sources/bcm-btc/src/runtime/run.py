"""Three-service BTC Umbrel runtime. ECX's enforcer is intentionally absent."""
import asyncio
import importlib.util
import json
import os
import sys
import threading
import time
from pathlib import Path
from common import NODE, GENESIS, chain_ready, load_settings, load_node_settings, node_rpc

SETTINGS = Path(os.environ.get('BTC_SETTINGS', '/settings'))
POOL = Path(os.environ.get('BTC_POOL_DATA', '/pool'))


def node_arguments(prune_mib):
    from common import validate_prune
    validate_prune(prune_mib)
    args = ['bitcoind', '-datadir=' + str(NODE), '-server=1',
            '-disablewallet=1', '-listen=0', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
            '-rpcport=18478', '-zmqpubhashblock=tcp://127.0.0.1:28338',
            '-prune=' + str(prune_mib), '-dbcache=512', '-maxmempool=128',
            '-maxconnections=20', '-par=2', '-printtoconsole=1']
    if os.environ.get('BTC_MINING_ONLY') == '1':
        from bcm.btc_transport import POOL_RPC_METHODS
        from common import NODE_RPC_METHODS

        methods = ','.join(sorted(NODE_RPC_METHODS | POOL_RPC_METHODS))
        args.extend(['-conf=/dev/null', '-nosettings', '-nodebuglogfile',
                     '-rpcwhitelist=__cookie__:' + methods])
    return args


def main():
    service = sys.argv[1] if len(sys.argv) > 1 else 'dashboard'
    if service == 'node':
        NODE.mkdir(parents=True, exist_ok=True)
        preferences = load_node_settings(SETTINGS)
        while preferences is None:
            print('Waiting for the owner to choose blockchain storage in app setup.', flush=True)
            time.sleep(2)
            preferences = load_node_settings(SETTINGS)
        os.execvp('bitcoind', node_arguments(preferences['prune_mib']))
    elif service == 'pool':
        while True:
            try:
                settings = load_settings(SETTINGS)
                if settings and chain_ready():
                    address = settings['payout']
                    script = node_rpc('validateaddress', address)['scriptPubKey']
                    # Compatibility metadata only: the isolated zero-fee builder
                    # emits one miner output, never a fee/support output.
                    config = {'enabled': True, 'network': 'main', 'state_dir': str(POOL),
                        'bind': '0.0.0.0', 'ports': {'low': 3338, 'high': 4338},
                        'nodes': {'btc': {'url': 'http://127.0.0.1:18478', 'cookie': str(NODE / '.cookie')}},
                        'fees': {'btc': {'address': address, 'script': script}}}
                    from bcm.btc_solo_runtime import Runtime
                    asyncio.run(Runtime(config).serve())
                    return
            except Exception:
                print('Mining gated: waiting for setup, verified BTC chain and current template.', flush=True)
            time.sleep(5)
    elif service == 'dashboard':
        path = Path(os.environ.get('BTC_DASHBOARD_DIR', '/opt/bcm/dashboard')) / 'server.py'
        spec = importlib.util.spec_from_file_location('btc_dashboard', path)
        dashboard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dashboard)
        from setup_server import create_handler
        handler = create_handler(dashboard, SETTINGS, os.environ.get('BCM_SETUP_PASSWORD', ''))
        import peer_sync
        peer_sync.start(SETTINGS)
        threading.Thread(target=dashboard.poll, daemon=True).start()
        threading.Thread(target=dashboard.LATENCY.poll, daemon=True).start()
        port = int(os.environ.get('BTC_DASHBOARD_PORT', '8098'))
        dashboard.ThreadingHTTPServer(('0.0.0.0', port), handler).serve_forever()
    else:
        raise ValueError('Unknown service')


if __name__ == '__main__':
    main()
