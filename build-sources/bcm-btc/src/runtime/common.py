"""Wallet-free per-install BTC settings; no payout fallback or fee address."""
import base64
import json
import os
import re
import tempfile
import threading
import urllib.request
from pathlib import Path

GENESIS = '000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f'
SETTINGS_LOCK = threading.Lock()
NODE = Path(os.environ.get('BTC_NODE_DATA', '/node'))
DEFAULT_PRUNE_MIB = 10240
NODE_RPC_METHODS = {'getblockchaininfo', 'getblockhash', 'getblockheader', 'getnetworkinfo',
                    'getnetworkhashps', 'getblocktemplate', 'validateaddress', 'getpeerinfo',
                    'getaddednodeinfo', 'addnode', 'disconnectnode'}
def chain_identity(rpc=None, height=None):
    rpc = node_rpc if rpc is None else rpc
    return rpc('getblockhash', 0) == GENESIS



def validate_prune(value):
    if type(value) is not int or (value != 0 and not 550 <= value <= 16777216):
        raise ValueError('Choose unpruned (0) or a block-file target of at least 550 MiB.')
    return value


def load_node_settings(directory):
    try:
        value = json.loads((Path(directory) / 'node.json').read_text())
    except FileNotFoundError:
        # Preserve the former fixed default for existing app data on upgrade.
        return {'prune_mib': DEFAULT_PRUNE_MIB, 'legacy_default': True} if load_settings(directory) else None
    if value.get('schema') != 1:
        raise ValueError('Invalid node settings')
    validate_prune(value.get('prune_mib'))
    return value


def save_node_settings(directory, prune_mib, rpc=None):
    validate_prune(prune_mib)
    rpc = node_rpc if rpc is None else rpc
    # Recovering an already-pruned block archive is a separate explicit operation.
    if rpc is not None:
        try:
            active = rpc('getblockchaininfo')
        except Exception:
            active = {}
        if prune_mib == 0 and active.get('pruned') and active.get('pruneheight', 0) > 0:
            raise ValueError('This node already removed old blocks. Restoring an unpruned archive requires a full blockchain re-download; this setting will not erase or reindex your data.')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    value = {'schema': 1, 'prune_mib': prune_mib}
    with SETTINGS_LOCK:
        fd, temporary = tempfile.mkstemp(prefix='.node-', dir=directory)
        try:
            with os.fdopen(fd, 'w') as output:
                json.dump(value, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, directory / 'node.json')
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return value


def node_rpc(method, *params):
    if method not in NODE_RPC_METHODS:
        raise ValueError('RPC method not allowed')
    auth = base64.b64encode((NODE / '.cookie').read_bytes().strip()).decode()
    request = urllib.request.Request('http://127.0.0.1:18478',
        data=json.dumps({'id': 1, 'method': method, 'params': params}).encode(),
        headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=8) as response:
        data = json.load(response)
    if data.get('error'):
        raise ValueError('Node rejected request')
    return data['result']


def load_settings(directory):
    try:
        data = json.loads((Path(directory) / 'installation.json').read_text())
    except FileNotFoundError:
        return None
    if (data.get('schema') != 1 or data.get('mode') != 'SOLO'
            or data.get('fee_percent') != 0
            or not re.fullmatch(r'[A-Za-z0-9]{14,128}', data.get('payout', ''))):
        raise ValueError('Invalid installation settings')
    return data


def configure_once(directory, address, rpc=node_rpc):
    with SETTINGS_LOCK:
        if load_settings(directory) is not None:
            raise FileExistsError('Setup already completed')
        if (not isinstance(address, str) or not re.fullmatch(r'[A-Za-z0-9]{14,128}', address)
                or rpc('getblockhash', 0) != GENESIS
                or rpc('validateaddress', address).get('isvalid') is not True):
            raise ValueError('Invalid BTC receiving address or chain')
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        value = {'schema': 1, 'mode': 'SOLO', 'payout': address, 'fee_percent': 0}
        fd, name = tempfile.mkstemp(prefix='.setup-', dir=directory)
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(value, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, directory / 'installation.json')
        finally:
            if os.path.exists(name):
                os.unlink(name)
        return value


def chain_ready(rpc=node_rpc):
    chain = rpc('getblockchaininfo')
    if (chain.get('chain') != 'main' or chain.get('initialblockdownload') is not False
            or chain.get('blocks') != chain.get('headers')
            or not chain_identity(rpc, chain.get('blocks', 0))):
        return None
    return chain
