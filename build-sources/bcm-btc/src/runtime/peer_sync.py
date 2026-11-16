"""Chain-specific, bounded sync assistance; never a source of consensus trust."""
import ipaddress
import json
import os
import random
import socket
import tempfile
import time
from pathlib import Path

from common import SETTINGS_LOCK, node_rpc

PROFILE = json.loads(Path(__file__).with_name('peer-network.json').read_text())
MAX_HELPERS = 7


def public_endpoint(peer):
    if not isinstance(peer, str):
        raise ValueError('Use public IPv4 addresses with ports.')
    try:
        host, port = peer.split(':')
        address = ipaddress.IPv4Address(host)
        if (not address.is_global or address.is_multicast or address.is_reserved
                or not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535):
            raise ValueError()
        return str(address) + ':' + str(int(port))
    except ValueError:
        raise ValueError('Each peer must be a public IPv4 address with a port from 1 to 65535.') from None


def validate(enabled, peers, automatic=True):
    if type(enabled) is not bool or type(automatic) is not bool or not isinstance(peers, list) or len(peers) > MAX_HELPERS:
        raise ValueError('Choose enabled or disabled and up to seven public IPv4 peers.')
    return {'schema': 1, 'enabled': enabled, 'automatic': automatic,
            'peers': list(dict.fromkeys(public_endpoint(p) for p in peers))}


def load(directory):
    try:
        value = json.loads((Path(directory) / 'peers.json').read_text())
    except FileNotFoundError:
        return validate(True, [], True)
    if not isinstance(value, dict) or value.get('schema') != 1:
        raise ValueError('Invalid peer settings.')
    # Existing Bitcoin Core beta.2 files remain readable, including an explicit disable.
    return validate(value.get('enabled'), value.get('peers'), value.get('automatic', True))


def save(directory, enabled, peers, automatic=True):
    value = validate(enabled, peers, automatic)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with SETTINGS_LOCK:
        fd, name = tempfile.mkstemp(prefix='.peers-', dir=directory)
        try:
            with os.fdopen(fd, 'w') as output:
                json.dump(value, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, directory / 'peers.json')
        finally:
            if os.path.exists(name):
                os.unlink(name)
    return value


def discover(profile, resolver=socket.getaddrinfo):
    candidates = []
    seeds = list(profile['dns_seeds'])
    random.SystemRandom().shuffle(seeds)
    for seed in seeds[:3]:
        try:
            rows = resolver(seed, profile['port'], socket.AF_INET, socket.SOCK_STREAM)
        except OSError:
            continue
        for row in rows[:32]:
            try:
                candidate = public_endpoint(row[4][0] + ':' + str(profile['port']))
                if candidate not in candidates:
                    candidates.append(candidate)
            except (ValueError, TypeError):
                continue
    random.SystemRandom().shuffle(candidates)
    return candidates[:16]


class PeerManager:
    def __init__(self, directory, rpc=node_rpc, profile=None, discovery=discover, clock=time.monotonic):
        self.directory, self.rpc = directory, rpc
        self.profile = PROFILE if profile is None else profile
        self.discovery, self.clock = discovery, clock
        self.managed, self.automatic = set(), set()
        self.discovery_due, self.tried = 0, set()
        self.activity = {}
        self.block_counters, self.block_received = {}, {}
        self.last_height, self.height_changed_at = None, None
        self.stall_retry_due = 0
        self.samples = []
        self.snapshot = None

    def eligible(self, chain, settings):
        height = chain.get('blocks')
        if (not settings['enabled'] or chain.get('chain') != 'main'
                or chain.get('initialblockdownload') is not True
                or type(height) is not int or height < 0):
            return False
        cutoff = self.profile.get('history_end')
        if cutoff is not None and height >= cutoff:
            return False
        if self.rpc('getblockhash', 0) != self.profile['genesis']:
            return False
        fork = self.profile.get('fork_height')
        return not (fork is not None and height >= fork
                    and self.rpc('getblockhash', fork) != self.profile['fork_hash'])

    def step(self):
        settings = load(self.directory)
        chain, peers = self.rpc('getblockchaininfo'), self.rpc('getpeerinfo')
        now = self.clock()
        eligible = self.eligible(chain, settings)
        connected = {p.get('addr') for p in peers}
        by_address = {p.get('addr'): p for p in peers}
        # Inflight requests do not prove that a peer is delivering block data.
        # Count recent completed block-message bytes, excluding headers/keepalives.
        counters = {}
        for peer in peers:
            key = (peer.get('addr'), peer.get('id'))
            counter = peer.get('bytesrecv_per_msg', {}).get('block')
            if type(counter) is int and counter >= 0:
                previous = self.block_counters.get(key)
                if previous is not None and counter > previous:
                    self.block_received[key] = now
                if previous is not None and counter < previous:
                    self.block_received.pop(key, None)
                counters[key] = counter
        self.block_counters = counters
        self.block_received = {k:t for k,t in self.block_received.items() if k in counters and 0 <= now-t < 120}
        block_sources = len(self.block_received)
        height = chain.get('blocks')
        if height != self.last_height or self.height_changed_at is None:
            self.last_height, self.height_changed_at = height, now
        # Traffic for later blocks cannot fill an earlier gap. Seek bounded
        # archive helpers when validation stops even if other peers send data.
        validation_stalled = eligible and now-self.height_changed_at >= 120
        stalled = validation_stalled and block_sources == 0
        for address in self.automatic:
            peer = by_address.get(address, {})
            block_bytes = peer.get('bytesrecv_per_msg', {}).get('block')
            counter = block_bytes if isinstance(block_bytes, int) else peer.get('bytesrecv', 0)
            previous, progressed = self.activity.setdefault(address, (0, now))
            if counter - previous >= 16384:
                self.activity[address] = (counter, now)
        downloaders = sum(bool(p.get('inflight')) for p in peers)
        desired = set(settings['peers']) if eligible else set()
        retired = set()
        if eligible and settings['automatic']:
            self.automatic -= desired
            # Retire only our automatic candidates after five minutes without block data.
            if now >= self.discovery_due or (validation_stalled and now >= self.stall_retry_due):
                healthy = {p for p in self.automatic if p in connected
                           and now - self.activity.get(p, (0, now))[1] < 300}
                retired = self.automatic - healthy
                self.automatic = healthy
                if downloaders < 4 or validation_stalled:
                    candidates = self.discovery(self.profile)
                    fresh = [p for p in candidates if p not in self.tried and p not in connected and p not in desired]
                    if not fresh:
                        self.tried.clear()
                        fresh = [p for p in candidates if p not in connected and p not in desired]
                    room = max(0, min(4, MAX_HELPERS - len(desired)) - len(self.automatic))
                    self.automatic.update(fresh[:room])
                    for peer in fresh[:room]:
                        self.activity[peer] = (0, now)
                    self.tried.update(fresh[:room])
                    if len(self.tried) > 128:
                        self.tried = set(fresh[:room])
                self.discovery_due = now + 300
                self.stall_retry_due = now + 120
            desired.update(sorted(self.automatic)[:max(0, MAX_HELPERS - len(desired))])
        else:
            self.automatic.clear()
            self.discovery_due = 0
        added = {p['addednode'] for p in self.rpc('getaddednodeinfo')}
        for peer in sorted(self.managed - desired):
            if peer in added:
                self.rpc('addnode', peer, 'remove')
            self.managed.discard(peer)
            details = by_address.get(peer, {})
            if peer in retired and (details.get('connection_type') == 'manual' or details.get('addnode') is True):
                self.rpc('disconnectnode', peer)
        for peer in sorted(desired):
            if peer not in added:
                self.rpc('addnode', peer, 'add')
            self.managed.add(peer)
        self.activity = {p: v for p, v in self.activity.items() if p in self.automatic}
        height = chain.get('blocks')
        if type(height) is int:
            self.samples.append((now, height))
            self.samples = [(t, h) for t, h in self.samples if now - t <= 300]
        rate = None
        if len(self.samples) > 1:
            elapsed = now - self.samples[0][0]
            if elapsed >= 20:
                rate = max(0, (height - self.samples[0][1]) / elapsed)
        self.snapshot = {'connected': len(peers), 'downloading': downloaders,
                         'pending_request_peers': downloaders, 'recent_block_sources': block_sources,
                         'stalled': stalled,
                         'validation_stalled': validation_stalled,
                         'eligible': eligible, 'helper_hints': len(self.managed),
                         'blocks_per_second': rate, 'height': height,
                         'state': ('Validation waiting — seeking archive helpers' if validation_stalled and not stalled and settings['automatic'] else
                                   'Validation waiting — block traffic continues' if validation_stalled and not stalled else
                                   'Waiting for block data — retrying helper sources' if stalled and settings['automatic'] else
                                   'Waiting for block data' if stalled else
                                   'Assisting initial sync' if eligible else
                                   'Disabled' if not settings['enabled'] else 'Idle — normal discovery continues'),
                         'source': self.profile['label'], 'observed_at': time.time()}

    def poll(self):
        while True:
            try:
                self.step()
            except Exception:
                self.snapshot = None
            time.sleep(20)


MANAGER = None


def start(directory):
    import threading
    global MANAGER
    MANAGER = PeerManager(directory)
    threading.Thread(target=MANAGER.poll, daemon=True).start()


def status(directory):
    snapshot = MANAGER.snapshot if MANAGER else None
    if snapshot and time.time() - snapshot['observed_at'] > 60:
        snapshot = None
    return {'saved': load(directory), 'active': snapshot,
            'network': PROFILE['label'], 'history_end': PROFILE.get('history_end')}
