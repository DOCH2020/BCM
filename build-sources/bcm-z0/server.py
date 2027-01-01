from relay import Pending, relay, check_templates
from http.client import HTTPException
import json, shutil, signal, subprocess, sys, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

DATA = Path('/chain')
status = {'online': False, 'mining': False}

from base64 import b64encode
from contextlib import ExitStack

DGB = DATA/'digibyte'
GENESIS = '7497ea1b465eb39f1c8f507bc877078fe016d6fcb6dfad3a64c98dcc6e1e8496'

def rpc(method, params=None, parent=False):
    if parent:
        cookie = (DGB/'.cookie').read_bytes().strip()
        auth = 'Basic '+b64encode(cookie).decode()
        port = 14022
    else:
        auth = 'Bearer '+(DATA/'rpc-token').read_text().strip()
        port = 9930
    body = dict(method=method, params=params if params is not None else ([] if parent else {}))
    if parent:
        body['id'] = 1
    req = Request(f'http://127.0.0.1:{port}',json.dumps(body).encode(),
                  {'Authorization':auth,'Content-Type':'application/json'})
    with urlopen(req,timeout=4) as response:
        reply = json.load(response)
    if reply.get('error'):
        raise ValueError('RPC rejected')
    return reply['result']

def read_status():
    report = rpc('getstallreport')
    if rpc('getinfo')['network'] != 'z0-main':
        raise ValueError('Unexpected network')
    fields = {key:int(report[key]) for key in ('height','finalized_height','tip_age')}
    for side in ('inbound','outbound'):
        fields[side] = int(report['peers'][side])
    anchor = next((a for a in report['anchors'] if a['ticker']=='DGB' and a['id']==1),{})
    return dict(fields,online=True,stalled=report['stalled'] is not False,
                conflict=report['finality_conflict'] is not None and report['finality_conflict'] is not False,
                anchor_height=anchor.get('tip_height'),anchor_fresh=anchor.get('fresh') is True)

def read_parent():
    data = rpc('getblockchaininfo',parent=True)
    if data['chain']!='main' or rpc('getblockhash',[0],True)!=GENESIS:
        raise ValueError('Unexpected parent')
    now=int(time.time())
    median=data.get('mediantime')
    return dict(online=True,median_age=now-median if type(median) is int else None,_tip=data['bestblockhash'],height=int(data['blocks']),headers=int(data['headers']),
                peers=int(rpc('getconnectioncount',parent=True)),ibd=data['initialblockdownload'] is not False,
                age=now-int(data['time']))

# Local readiness policy only. Never alter a node timestamp or a block template.
DGB_TIP_LEAD_SECONDS = 30
DGB_MAX_LEAD_SECONDS = 360

def wait_reason(z,d):
    if not z.get('online'): return 'Waiting for Z0'
    if z['conflict']: return 'Check Z0 finality'
    if z['height']<=0 or z['inbound']+z['outbound']==0 or not 0<=z['tip_age']<=180:
        return 'Waiting for a recent Z0 block'
    if not d.get('online'): return 'Waiting for DigiByte'
    if d['peers']<=0 or d['ibd'] or d['height']<=0 or d['height']!=d['headers']:
        return 'Waiting for DigiByte sync'
    if type(d.get('age')) is not int or d['age']>180:
        return 'Waiting for DigiByte sync'
    if d['age'] < -DGB_TIP_LEAD_SECONDS:
        median=d.get('median_age')
        if (d['age'] < -DGB_MAX_LEAD_SECONDS or type(median) is not int
                or not -DGB_TIP_LEAD_SECONDS<=median<=180):
            return 'DigiByte tip over 30s ahead'
    return None

def checks(z,d):
    wait = wait_reason(z,d)
    if wait: return wait
    if not z['anchor_fresh']: return 'DigiByte anchor is stale'
    if z['stalled']: return 'Z0 reports a stall'
    return 'Solo payout verification pending'

def sample(fn):
    try:
        return fn()
    except (HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return {'online':False}

def refresh_feed(z,d,pending):
    if wait_reason(z,d):
        pending.clear()
        return 'Waiting for sync'
    try:
        return relay(rpc,d['height'],pending)
    except (HTTPException,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        pending.clear()
        return 'Relay unavailable'

def relay_state(z,d,feed,queued):
    wait=wait_reason(z,d)
    if wait: return wait
    if queued is not None: return 'Awaiting confirmation'
    return feed

def health_line(z,d,queued=None,reason='unknown'):
    confirmed=z.get('anchor_height')
    return ('Z0 height={} peers={} DGB blocks={} headers={} peers={} mining=disabled'
            ' anchor_confirmed={} queued_through={} tip_age_s={} relay="{}"').format(
        z.get('height','waiting'),z.get('inbound',0)+z.get('outbound',0),
        d.get('height','waiting'),d.get('headers','waiting'),d.get('peers',0),
        confirmed if type(confirmed) is int else 'waiting',queued if queued is not None else 'none',
        z.get('tip_age','waiting'),reason)

def probe(z,d,results):
    if wait_reason(z,d) or not z.get('anchor_fresh'):
        return
    for algo in ('sha256d','scrypt'):
        if results.get(algo,'').startswith('Matched '):
            continue
        try:
            # Public genesis capability only. No wallet, work distribution or submission.
            recipient=json.loads((DATA/'genesis.json').read_text())['development_capability']
            outcome=check_templates(rpc,algo,recipient,proposal=True)
        except (HTTPException,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
            outcome='Check unavailable'
        if results.get(algo)!=outcome:
            print(f'Local template check {algo}: {outcome}',flush=True)
            results[algo]=outcome

def wait_for_parent(tip,*,clock=time.monotonic,sleep=time.sleep):
    """Wake on the next DigiByte block, with a ten-second periodic health check."""
    deadline=clock()+10
    if tip:
        try:
            while deadline-clock()>.01:
                ms=max(1,min(2000,int(1000*(deadline-clock()))))
                before=clock()
                result=rpc('waitfornewblock',[ms],True)
                if result['hash']!=tip:
                    # Bound processing during bursts. A new iteration reads the actual tip.
                    received=clock()
                    if received-before<.1:sleep(.1)
                    return received
                if clock()-before<ms/2000:break
        except (HTTPException,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            pass
    sleep(max(0,deadline-clock()))

def poll():
    global status
    last_log=0
    previous=None
    pending=Pending()
    results={}
    retry=0
    notified=None
    while True:
        z,d = sample(read_status),sample(read_parent)
        tip=d.pop('_tip',None)
        feed=refresh_feed(z,d,pending)
        queued=pending.height if pending.base else None
        if notified is not None:
            elapsed=round((time.monotonic()-notified)*1000)
            result=('queued' if queued is not None and queued==d.get('height') else
                    'current' if feed=='Anchor current' else 'waiting')
            print(f"DGB notification height={d.get('height')} relay={result} elapsed_ms={elapsed} tip_age_s={d.get('age')} median_age_s={d.get('median_age')}",flush=True)
        if time.monotonic()>=retry:
            probe(z,d,results)
            retry=time.monotonic()+60
        status = dict(z,dgb=d,mining=False,reason=checks(z,d),relay=feed,queued_through=queued,
                      template_checks=results.copy())
        reason=relay_state(z,d,feed,queued)
        state=(z.get('online'),d.get('online'),queued,reason)
        if state!=previous or time.monotonic()-last_log>=120:
            print(health_line(z,d,queued,reason),flush=True)
            last_log=time.monotonic()
            previous=state
        watch=(z.get('online') and not z.get('conflict') and d.get('online')
               and not d.get('ibd') and d.get('peers',0)>0 and d['height']==d['headers'])
        notified=wait_for_parent(tip if watch else None)

def launch_parent():
    DGB.mkdir(exist_ok=True)
    return subprocess.Popen(['digibyted',f'-datadir={DGB}','-server=1','-disablewallet=1',
        '-rpcbind=127.0.0.1','-rpcallowip=127.0.0.1','-rpcport=14022','-listen=0',
        '-prune=2048','-dbcache=256','-maxconnections=8','-par=2','-printtoconsole=0','-nodebuglogfile'])

def stop(child):
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=80)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/api/status':
            lanes=getattr(self.server,'lanes',{})
            reports={name:lane.meter.snapshot() for name,lane in lanes.items()}
            payload=dict(status,lanes=reports)
            monitor=getattr(self.server,'gpu_monitor',None)
            if monitor:
                payload.update(gpu=monitor(),lab=True,reason='Local QPoW test only')
            content, mime = json.dumps(payload,allow_nan=False).encode(), 'application/json'
        elif path in ('/', '/style.css', '/app.js','/gpu-data.js', '/bcm-logo.webp', '/z0-crystal.png'):
            file = Path(__file__).parent / 'public' / (path[1:] or 'index.html')
            content = file.read_bytes()
            mime = {'.html':'text/html', '.css':'text/css', '.js':'application/javascript', '.png':'image/png', '.webp':'image/webp'}[file.suffix]
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(content)

def launch():
    for name in ('payment-suites','stake-suites','epoch-roots'):
        shutil.copytree(Path('/bundle')/name, DATA/name, dirs_exist_ok=True)
    genesis = DATA/'genesis.json'
    if not genesis.exists():
        shutil.copyfile('/bundle/genesis.json', genesis)
    if genesis.read_bytes() != Path('/bundle/genesis.json').read_bytes():
        raise RuntimeError('Unexpected genesis')
    args = next(s.split('=',1)[1].split() for s in Path('/main.env').read_text().splitlines() if s.startswith('Z0D_ARGS='))
    return subprocess.Popen(['z0d',*args,str(DATA),'127.0.0.1:9930','0.0.0.0:9931'])

if __name__ == '__main__':
    node = '--node' in sys.argv
    server = ThreadingHTTPServer(('0.0.0.0' if node else '127.0.0.1',8116),Handler)
    if not node:
        server.serve_forever()
    else:
        end = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: end.set())
        signal.signal(signal.SIGINT, lambda *_: end.set())
        with ExitStack() as stack:
            children = []
            for start in (launch,launch_parent):
                child = start()
                children.append(child)
                stack.callback(stop,child)
            threading.Thread(target=poll,daemon=True).start()
            threading.Thread(target=server.serve_forever,daemon=True).start()
            while not end.wait(1):
                if any(child.poll() is not None for child in children):
                    sys.exit('Node exited unexpectedly')
