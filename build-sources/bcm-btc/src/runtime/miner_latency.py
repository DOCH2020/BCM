"""Opt-in, bounded read-only miner API telemetry; never configures miners."""
import ipaddress
import json
import math
import os
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STRATUM_PORTS = (int(os.environ.get('BTC_STRATUM_PORT', '3338')),
                 int(os.environ.get('BTC_STRATUM_HIGH_PORT', '4338')))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def validate(value):
    if not isinstance(value, dict): raise ValueError('Invalid telemetry settings.')
    sources = value.get('sources', [])
    hosts = value.get('pool_hosts', [])
    if not isinstance(sources, list) or len(sources) > 16 or not isinstance(hosts, list) or len(hosts) > 16:
        raise ValueError('Use at most 16 miners and pool hosts.')
    clean = []
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get('host'), str): raise ValueError('Enter a miner IP address.')
        ip = ipaddress.ip_address(source['host'])
        if ip.version != 4 or not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise ValueError('Enter a private LAN IPv4 miner address.')
        if source.get('kind') not in ('harlo', 'axeos'):
            raise ValueError('Choose Harlo or AxeOS.')
        item = {'host': str(ip), 'kind': source['kind']}
        if any(s['host'] == item['host'] for s in clean):
            raise ValueError('Each miner address must be unique.')
        clean.append(item)
    import re
    if any(not isinstance(h, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', h) for h in hosts):
        raise ValueError('Enter pool hostnames or IP addresses without a scheme or port.')
    return {'sources': clean, 'pool_hosts': sorted(set(h.lower().rstrip('.') for h in hosts))}

def load(directory):
    try:
        return validate(json.loads((Path(directory)/'miner-telemetry.json').read_text()))
    except FileNotFoundError:
        return {'sources': [], 'pool_hosts': []}

def save(directory, value):
    value = validate(value)
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.miner-', dir=directory)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(value, f); f.flush(); os.fsync(f.fileno())
        os.replace(name, directory/'miner-telemetry.json')
    finally:
        if os.path.exists(name): os.unlink(name)
    return value

def read_source(source, hosts, opener=None):
    source = validate({'sources': [source], 'pool_hosts': list(hosts)})['sources'][0]
    kind = source['kind']
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    path = '/api/pools' if kind == 'harlo' else '/api/system/info'
    with opener.open('http://' + source['host'] + path, timeout=2) as response:
        data = response.read(512001)
    if len(data) > 512000: raise ValueError('Miner response too large')
    data = json.loads(data)
    pools = data.get('pools', []) if kind == 'harlo' else ([{'host': data.get('stratumURL'), 'port': data.get('stratumPort'), 'user': data.get('stratumUser'), 'connected': data.get('isUsingFallbackStratum') is False, 'latency_ms': data.get('responseTime')}])
    result = {}
    for pool in pools:
        host = str(pool.get('host') or '').lower().rstrip('.')
        if pool.get('connected') is not True or host not in hosts or pool.get('port') not in STRATUM_PORTS: continue
        user, ms = pool.get('user'), pool.get('latency_ms')
        if not isinstance(user, str) or '.' not in user: continue
        if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not math.isfinite(ms) or ms < 0: continue
        result[user] = {'latency_ms': float(ms), 'latency_at': time.time(), 'latency_source': 'Miner-reported pool response time'}
    return result

class Collector:
    def __init__(self, directory):
        self.directory = directory; self.samples = {}; self.lock = threading.Lock()
    def refresh(self):
        try: settings = load(self.directory)
        except (OSError, ValueError, TypeError, KeyError, AttributeError): settings = {'sources': [], 'pool_hosts': []}
        samples = {}
        hosts = set(settings['pool_hosts']) | {os.environ.get('BTC_LAN_HOST', 'umbrel.local').lower().rstrip('.')}
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(read_source, source, hosts) for source in settings['sources']]
            for future in futures:
                try:
                    for name, sample in future.result(timeout=10).items():
                        if name in samples: sample = {'latency_ms': None, 'latency_at': time.time(), 'latency_source': 'Multiple devices use this worker name'}
                        samples[name] = sample
                except (OSError, ValueError, KeyError, TypeError, AttributeError, TimeoutError): pass
        with self.lock: self.samples = samples
    def attach(self, workers):
        now = time.time()
        with self.lock: samples = dict(self.samples)
        for worker in workers:
            worker.update(latency_ms=None, latency_at=None, latency_source='No fresh miner telemetry')
            sample = samples.get(worker['name'])
            if sample and 0 <= now-sample['latency_at'] < 30: worker.update(sample)
    def poll(self):
        while True:
            self.refresh(); time.sleep(10)
