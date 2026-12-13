"""BTC data adapter for the unchanged ECX graphical panel contract."""
import copy
import json
import math
import mimetypes
import os
import re
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from common import GENESIS, NODE, load_settings, node_rpc, chain_identity

ROOT = Path(__file__).parent
MINING_ONLY = os.environ.get('BTC_MINING_ONLY') == '1'
BABEL_ASSETS = {'index.html', 'babel.css', 'babel.js', 'babel_core.js'}
POOL = Path(os.environ.get('BTC_POOL_DATA', '/pool'))
TELEMETRY = Path(os.environ.get('BTC_TELEMETRY', '/telemetry'))
SETTINGS = Path(os.environ.get('BTC_SETTINGS', '/settings'))
CACHE = {'generated_at': 0, 'fresh': False}
LOCK = threading.Lock()
PAYOUT = ''
from miner_latency import Collector
LATENCY = Collector(SETTINGS)


def database():
    TELEMETRY.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(TELEMETRY / 'dashboard.sqlite3')
    db.row_factory = sqlite3.Row
    db.executescript('''
      PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS cursor(id INTEGER PRIMARY KEY, identity TEXT, offset INTEGER);
      CREATE TABLE IF NOT EXISTS shares(id INTEGER PRIMARY KEY, ts REAL, address TEXT,
        name TEXT, accepted INTEGER, difficulty REAL, proof REAL, reason TEXT);
      CREATE INDEX IF NOT EXISTS share_time ON shares(ts);
      CREATE INDEX IF NOT EXISTS share_address_proof ON shares(address,accepted,proof DESC);
      CREATE TABLE IF NOT EXISTS smasher_cycles(hash TEXT PRIMARY KEY, reset_at REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS tip(id INTEGER PRIMARY KEY, hash TEXT, height INTEGER, observed REAL);
    ''')
    if not MINING_ONLY:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS babel_records(address TEXT PRIMARY KEY,proof REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS babel_achievements(scope TEXT,level INTEGER,earned_at REAL,
            proof REAL,network_difficulty REAL,PRIMARY KEY(scope,level));
        ''')
    return db


def ingest(db):
    """Incremental, transactionally checkpointed reader; never edits pool data."""
    path = POOL / 'shares.jsonl'
    if not path.exists():
        return
    stat = path.stat()
    identity = str(stat.st_dev) + ':' + str(stat.st_ino)
    saved = db.execute('SELECT identity,offset FROM cursor WHERE id=1').fetchone()
    offset = saved['offset'] if saved and saved['identity'] == identity and stat.st_size >= saved['offset'] else 0
    with path.open('rb') as stream:
        stream.seek(offset)
        # Bounded catch-up. A subsequent poll continues from this checkpoint.
        budget = 16 * 1024 * 1024
        while budget > 0:
            position = stream.tell()
            line = stream.readline(65537)
            if not line or not line.endswith(b'\n'):
                stream.seek(position)
                break
            budget -= len(line)
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if event.get('event') != 'share':
                continue
            at, work, proof = event.get('at'), event.get('difficulty'), event.get('share_difficulty_network')
            if not isinstance(at, (int, float)) or not math.isfinite(at):
                continue
            work = work if isinstance(work, (int, float)) and math.isfinite(work) and work > 0 else 0
            proof = proof if isinstance(proof, (int, float)) and math.isfinite(proof) and proof > 0 else None
            db.execute('INSERT INTO shares(ts,address,name,accepted,difficulty,proof,reason) VALUES(?,?,?,?,?,?,?)',
                (at, event.get('address'), str(event.get('address') or '')+'.'+str(event.get('worker') or ''), event.get('accepted') is True,
                 work, proof, event.get('reason')))
            if not MINING_ONLY and event.get('accepted') is True and proof is not None and isinstance(event.get('address'),str):
                db.execute('INSERT INTO babel_records VALUES(?,?) ON CONFLICT(address) DO UPDATE SET proof=max(proof,excluded.proof)',
                    (event['address'],proof))
        db.execute('INSERT OR REPLACE INTO cursor VALUES(1,?,?)', (identity, stream.tell()))
    db.commit()


def metrics(rows, start):
    subset = [row for row in rows if row['ts'] >= start]
    accepted = [row for row in subset if row['accepted']]
    return {'accepted': len(accepted), 'rejected': len(subset) - len(accepted),
        'hashrate': sum(row['difficulty'] for row in accepted) * 2**32 / max(1, time.time() - start),
        'best_proof': max((row['proof'] for row in accepted if row['proof']), default=None)}


def award_ascent(db, difficulty, ready, now):
    """Persist earned floors in the observer process, even with no browser open."""
    if not ready or not isinstance(difficulty,(int,float)) or not math.isfinite(difficulty) or difficulty<=0:
        return
    proofs = list(db.execute('SELECT address,proof FROM babel_records'))
    best = max((row[1] for row in proofs),default=None)
    if best is not None: proofs.append(('',best))
    thresholds = [.1,.25,.5,1,2,5,10,25,50,75,90,100]
    for address, proof in proofs:
        if not isinstance(address,str) or not math.isfinite(proof) or proof<0:continue
        for level, threshold in enumerate(thresholds,1):
            if proof/difficulty*100 >= threshold:
                db.execute('INSERT OR IGNORE INTO babel_achievements VALUES(?,?,?,?,?)',
                    (address,level,now,proof,difficulty))
    db.commit()


def ascent_history(db, address):
    return [dict(level=level,observed_at=at,proof=proof,network_difficulty=difficulty)
        for level,at,proof,difficulty in db.execute(
            'SELECT level,earned_at,proof,network_difficulty FROM babel_achievements WHERE scope=? ORDER BY level DESC LIMIT 12',(address,))]


def snapshot(address=''):
    with LOCK:
        result = copy.deepcopy(CACHE)
    now = time.time()
    result['fresh'] = 0 <= now - result.get('generated_at', 0) < 20
    result['snapshot_age'] = now - result.get('generated_at', 0)
    result['server_time'] = now
    if not result['fresh']:
        return result
    with closing(database()) as db:
        where, args = (' AND address=?', [address]) if address else ('', [])
        rows = [dict(row) for row in db.execute('SELECT * FROM shares WHERE ts>=? AND ts<=?' + where + ' ORDER BY ts DESC LIMIT 50001', [now - 604800, now] + args)]
        limited = len(rows) > 50000
        rows = rows[:50000]
        windows = {str(seconds): metrics(rows, now - seconds) for seconds in [300, 900]}
        # Use fixed window denominators, independent of collection duration.
        for seconds in [300, 900]:
            accepted = [row for row in rows if row['accepted'] and row['ts'] >= now - seconds]
            windows[str(seconds)]['hashrate'] = sum(row['difficulty'] for row in accepted) * 2**32 / seconds
        global_work = db.execute('SELECT coalesce(sum(difficulty),0) FROM shares WHERE accepted=1 AND ts>=?', (now-900,)).fetchone()[0]
        result.update(windows=windows, pool_hashrate=global_work * 2**32 / 900,
            ledger_available=result.get('pool_fresh', False), ledger_at=now,
            shares=[], display_shares=[], peak_windows={}, workers=[])
        for row in rows[:1000]:
            value = dict(ts=row['ts'], name=row['name'], proof_difficulty=row['proof'],
                status='Accepted' if row['accepted'] else 'Rejected', reason=row['reason'])
            result['shares'].append(value)
        if not result.get('pool_fresh'): result['pool_hashrate'] = None
        result['display_shares'] = result['shares']  # UI filters before limiting visible rows
        record = db.execute('SELECT ts,proof,name FROM shares WHERE accepted=1 AND proof IS NOT NULL' + where + ' ORDER BY proof DESC LIMIT 1', args).fetchone()
        result['record_share'] = dict(ts=record['ts'], proof_difficulty=record['proof'], worker=record['name']) if record else None
        if not MINING_ONLY:
            thresholds = [.1,.25,.5,1,2,5,10,25,50,75,90,100]
            levels = {row[0] for row in db.execute('SELECT level FROM babel_achievements WHERE scope=?',(address,))}
            result['babel'] = dict(scope=address,history=ascent_history(db,address),unlocked=[level in levels for level in range(1,13)],
                thresholds=thresholds,basis='best_accepted_proof_over_observed_network_difficulty')
        recent = [row for row in rows if row['ts'] >= now - 900]
        for name in sorted({row['name'] for row in recent if row['name']}):
            own = [row for row in rows if row['name'] == name]
            active = [row for row in own if row['ts'] >= now-300 and row['accepted']]
            latest = next((row for row in own if row['accepted']), None)
            best = db.execute('SELECT max(proof) FROM shares WHERE accepted=1 AND name=?' + where, [name] + args).fetchone()[0]
            result['workers'].append(dict(name=name, hashrate5=sum(row['difficulty'] for row in active)*2**32/300,
                shares_per_second=len(active)/300, best_proof=best, last_share=latest['ts'] if latest else None,
                last_proof=latest['proof'] if latest else None, blocks_verified=None,
                block_count_available=False, latency_ms=None, latency_source='Not reported'))
        for label, seconds in [('1H',3600),('24H',86400),('3D',259200),('7D',604800)]:
            selected = [row for row in rows if row['ts'] >= now-seconds]
            accepted = [row for row in selected if row['accepted']]
            buckets, counts, peaks = [None]*48, [0]*48, [None]*48
            for row in accepted:
                if row['proof'] is None:
                    continue
                index = min(47, max(0, int((row['ts'] - (now-seconds))*48/seconds)))
                counts[index] += 1
                if buckets[index] is None or row['proof'] > buckets[index]:
                    buckets[index], peaks[index] = row['proof'], {'at':row['ts'], 'worker':row['name']}
            result['peak_windows'][label] = dict(start=now-seconds,end=now,buckets=buckets,bucket_counts=counts,
                bucket_peaks=peaks,accepted=len(accepted),rejected=len(selected)-len(accepted),
                workers=len({row['name'] for row in accepted}),best=max((n for n in buckets if n),default=None),limited=limited)
        candidates = result.get('candidates', [])
        result['candidates'] = [row for row in candidates if not address or row.get('address') == address]
        result['ledger_confirmed_blocks'] = sum(row.get('verified_active', False) for row in result['candidates']) if result.get('candidate_history_complete') else None
        for worker in result['workers']:
            worker['block_count_available'] = result.get('candidate_history_complete', False)
            worker['blocks_verified'] = sum(row.get('verified_active', False) and row.get('worker') == worker['name'] for row in result['candidates']) if worker['block_count_available'] else None
        confirmed = [row for row in candidates if row.get('verified_active')]
        latest = max(confirmed, key=lambda row: (row['height'], row['ts']), default=None)
        cycle = latest['hash'] if latest else 'pool-start'
        reset_at = 0
        if latest:
            # Reset when this block is first verified, after its winning share was
            # recorded. Candidate creation precedes the share log and is not a
            # safe cutoff. Persist the verification boundary across restarts.
            db.execute('INSERT OR IGNORE INTO smasher_cycles(hash,reset_at) VALUES(?,?)', (cycle, now))
            db.commit()
            reset_at = db.execute('SELECT reset_at FROM smasher_cycles WHERE hash=?', (cycle,)).fetchone()[0]
        exclude, excluded = '', []
        if latest and re.fullmatch('[0-9a-fA-F]{64}', latest['hash']):
            # The submit RPC can finish after verification was observed. Exclude
            # the winning header proof even if its share log arrives later.
            winning_proof = ((0xffff << (8*(0x1d-3))) / max(1, int(latest['hash'], 16)))
            exclude, excluded = ' AND proof!=?', [winning_proof]
        best = db.execute('SELECT max(proof) FROM shares WHERE accepted=1 AND ts>?' + where + exclude, [reset_at] + args + excluded).fetchone()[0]
        result['block_smasher'] = dict(available=result.get('candidate_history_complete', False),
            cycle=cycle, reset_at=reset_at, best_proof=best or 0,
            basis='last_confirmed_pool_block' if latest else 'pool_start')
        anchor = max((row['ts'] for row in candidates if row.get('verified_active')), default=0)
        work = db.execute('SELECT coalesce(sum(difficulty),0),min(ts) FROM shares WHERE accepted=1 AND ts>?', (anchor,)).fetchone()
        result['pool_effort'] = dict(available=result.get('candidate_history_complete',False),assigned_work=work[0],started_at=anchor or work[1],
            basis='last_confirmed_pool_block' if anchor else 'pool_start')
    LATENCY.attach(result['workers'])
    return result


def collect():
    now = time.time()
    chain = node_rpc('getblockchaininfo')
    identity = chain_identity(node_rpc, chain['blocks'])
    network = node_rpc('getnetworkinfo')
    ready = identity and chain['chain'] == 'main' and not chain['initialblockdownload'] and chain['blocks'] == chain['headers']
    template = node_rpc('getblocktemplate', {'rules':['segwit']}) if ready else {}
    template_ready = bool(template and template['height'] == chain['blocks']+1 and template['previousblockhash'] == chain['bestblockhash'])
    try:
        pool = json.loads((POOL/'status.json').read_text())
        pool_fresh = -5 <= now-pool['generated_at'] < 20 and -5 <= now-pool['source_at'] < 20
    except (OSError, ValueError, KeyError):
        pool, pool_fresh = {}, False
    with closing(database()) as db:
        ingest(db)
        if not MINING_ONLY:
            award_ascent(db,chain['difficulty'],template_ready and pool_fresh and pool.get('gate_ready'),now)
        tip = db.execute('SELECT * FROM tip WHERE id=1').fetchone()
        if not tip or tip['hash'] != chain['bestblockhash']:
            db.execute('INSERT OR REPLACE INTO tip VALUES(1,?,?,?)', (chain['bestblockhash'],chain['blocks'],now))
            db.commit()
        tip = db.execute('SELECT * FROM tip WHERE id=1').fetchone()
    candidates = []
    candidate_history_complete = True
    ledger = POOL/'candidates.sqlite3'
    if ledger.exists():
        with closing(sqlite3.connect(ledger.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            candidate_history_complete = db.execute('SELECT count(*) FROM candidates').fetchone()[0] <= 100
            for hash_,height,at,result,payout in db.execute('SELECT hash,height,created,result,payout FROM candidates ORDER BY created DESC LIMIT 100'):
                item = dict(hash=hash_,height=height,ts=at,status='accepted' if result=='null' else 'pending' if result is None else 'rejected',
                    address=json.loads(payout).get('address'),worker=str(json.loads(payout).get('address') or '')+'.'+str(json.loads(payout).get('worker') or ''),verified_active=False,confirmations=None)
                try:
                    header = node_rpc('getblockheader', hash_)
                    item.update(confirmations=header.get('confirmations'),verified_active=header.get('confirmations',0)>0,
                        verified_orphan=header.get('confirmations',0)<0)
                except Exception:
                    if result == 'null': candidate_history_complete = False
                candidates.append(item)
    saved = load_settings(SETTINGS)
    return dict(generated_at=now,lan_host=os.environ.get('BTC_LAN_HOST','umbrel.local'),mode='SOLO',payout=saved['payout'] if saved else '',
        pool_fresh=pool_fresh,mining_ready=bool(template_ready and pool_fresh and pool.get('gate_ready')),
        template_ready=template_ready,network_difficulty=chain['difficulty'],network_tip_hash=chain['bestblockhash'],
        node=dict(blocks=chain['blocks'],headers=chain['headers'],verification=chain['verificationprogress']*100,
            ibd=chain['initialblockdownload'],fork_verified=identity,connections=network['connections'],disk_free=shutil.disk_usage(NODE).free),
        estimates=dict(network_hashrate=node_rpc('getnetworkhashps'),reward=template.get('coinbasevalue',0)/1e8 if template else None),
        round=dict(available=template_ready,height=chain['blocks']+1,tip_hash=chain['bestblockhash'],started_at=tip['observed']),
        candidates=candidates,candidate_history_complete=candidate_history_complete)


def poll():
    global CACHE
    while True:
        try:
            value = collect()
            with LOCK:
                CACHE = value
        except Exception:
            with LOCK:
                CACHE = {'generated_at':0,'fresh':False}
        time.sleep(5)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path == '/status.json':
            address = parse_qs(request.query).get('address',[''])[0]
            if address and not re.fullmatch('[A-Za-z0-9]{14,128}',address):
                self.send_error(400)
                return
            payload, mime = json.dumps(snapshot(address),allow_nan=False).encode(), 'application/json'
        else:
            name = request.path.lstrip('/')
            if request.path == '/':
                name = 'mining.html' if MINING_ONLY else 'index.html'
            allowed = {p.name for p in ROOT.iterdir() if p.suffix in {'.html','.css','.js','.png','.webp'}}
            if name not in allowed or (MINING_ONLY and name in BABEL_ASSETS):
                self.send_error(404)
                return
            payload = (ROOT/name).read_bytes()
            if name == 'mining.html':
                link = b'<a href="/">\xe2\x86\x90 Babel Tower Ascend</a> / '
                if MINING_ONLY:
                    link = b'<a href="/setup">Set up mining</a> / ' if load_settings(SETTINGS) is None else b''
                    ports = (int(os.environ.get('BTC_STRATUM_PORT', '3338')),
                             int(os.environ.get('BTC_STRATUM_HIGH_PORT', '4338')))
                    replacements = {b'3338': str(ports[0]).encode(), b'4338': str(ports[1]).encode()}
                    payload = re.sub(rb'\b(?:3338|4338)\b', lambda match: replacements[match[0]], payload)
                    html = f'<html data-stratum-port="{ports[0]}" data-stratum-high-port="{ports[1]}" '
                    payload = payload.replace(b'<html ', html.encode(), 1)
                payload = payload.replace(b'<!-- app-navigation -->', link, 1)
            mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(payload)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(payload)
