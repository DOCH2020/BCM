"""Bounded Bitcoin Stratum transport and local wallet-free RPC client."""
import asyncio,base64,collections,json,os,pathlib,re,secrets,sqlite3,time,urllib.request,urllib.error
from dataclasses import dataclass

PROFILES={'low':{'start':65536,'minimum':128,'maximum':50000000},'high':{'start':1048576,'minimum':1048576,'maximum':50000000}}
POOL_RPC_METHODS = {
    'getblockchaininfo', 'getblockhash', 'getblocktemplate', 'getconnectioncount',
    'getnetworkhashps', 'getblockheader', 'getblockcount', 'getbestblockhash',
    'validateaddress', 'submitblock',
}

class RPC:
    def __init__(self,config):self.config=config
    def __call__(self,coin,method,params=None):
        if coin!=self.config.get('coin','btc') or method not in POOL_RPC_METHODS:raise ValueError('Bitcoin RPC method not allowed')
        conf=self.config['nodes'][coin]
        if not conf['url'].startswith('http://127.0.0.1:'):raise ValueError('local RPC only')
        auth=pathlib.Path(conf['cookie']).read_text().strip()
        req=urllib.request.Request(conf['url'],data=json.dumps({'id':1,'method':method,'params':params or []}).encode(),headers={'Authorization':'Basic '+base64.b64encode(auth.encode()).decode()})
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def decode(response):
            limit = conf.get('response_limit')
            if limit is None:
                return json.load(response)
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise ValueError('Bitcoin RPC response exceeded limit')
            return json.loads(payload)
        try:
            with opener.open(req,timeout=20 if method=='getblockchaininfo' else 5) as response:data=decode(response)
        except urllib.error.HTTPError as error:
            with error:data=decode(error)
        if data.get('error'):raise ValueError('Bitcoin RPC rejected '+method)
        return data['result']

def atomic(path,data):
    temp=path.with_suffix('.tmp')
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|getattr(os,'O_NOFOLLOW',0),0o640)
    with os.fdopen(fd,'w') as stream:json.dump(data,stream,allow_nan=False);stream.flush();os.fsync(stream.fileno())
    os.replace(temp,path)

@dataclass(frozen=True)
class Payout:
    coin:str
    miner_address:str
    miner_script:str
    fee_address:str
    fee_script:str
    fee_basis_points:int=0

class Transport:
    def __init__(self,config,backend=None):
            self.config=config;self.rpc=backend or RPC(config);self.directory=pathlib.Path(config['state_dir']);self.directory.mkdir(parents=True,exist_ok=True)
            self.db=sqlite3.connect(self.directory/'candidates.sqlite3');self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS candidates(coin TEXT,hash TEXT,created REAL,height INTEGER,block TEXT,payout TEXT,result TEXT,PRIMARY KEY(coin,hash))');self.db.commit()
            if 'confirmations' not in {r[1] for r in self.db.execute('PRAGMA table_info(candidates)')}:
                self.db.execute('ALTER TABLE candidates ADD COLUMN confirmations INTEGER NOT NULL DEFAULT 0');self.db.commit()
            self.clients={};self.templates=None;self.observed=0;self.ready=False;self.reason='starting';self.serial=0;self.servers=[];self.counts={'accepted':0,'rejected':0};self.last_sync_check=0;self.sync={};self.node_metrics={};self.closing=False;self.metrics_task=None

    async def call(self,coin,method,params=[]):return await asyncio.to_thread(self.rpc,coin,method,params)

    def log(self,event):
            fd=os.open(self.directory/'shares.jsonl',os.O_WRONLY|os.O_APPEND|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o640)
            with os.fdopen(fd,'a') as stream:stream.write(json.dumps({'at':time.time(),**event})+'\n')

    async def validate(self,coin,address):
            result=await self.call(coin,'validateaddress',[address]);script=result.get('scriptPubKey')
            if result.get('isvalid') is not True or not isinstance(script,str) or not re.fullmatch('[0-9a-fA-F]{2,160}',script):raise ValueError('invalid_'+coin+'_address')
            return script.lower()

    def queue_issue(self,session):
            # One pending update per connection: a slow reader cannot stall other miners.
            session['issue_pending']=True
            if session.get('issue_task') is None or session['issue_task'].done():
                session['issue_task']=asyncio.create_task(self.flush_issue(session))

    async def flush_issue(self,session):
            try:
                while session.pop('issue_pending',False) and not self.closing:
                    await self.issue(session)
            except (OSError,ValueError,asyncio.TimeoutError,ConnectionError):
                self.log({'event':'worker_send_failed','worker':session.get('worker'),'profile':session['profile']})
                session['writer'].close()

    def adjust(self,session):
            now=time.monotonic();elapsed=now-session['retarget_at']
            if elapsed<=0:return
            count=session['interval_shares'];old=session['difficulty']
            # Count actual assigned work, so late shares at an older difficulty cannot
            # multiply the next difficulty estimate after a rapid upward adjustment.
            work=session.get('interval_work',old*count)
            desired=work*15/elapsed if count else old*.5
            fast_up=session['profile']=='high' and elapsed>=3 and count>=8 and desired>old*4
            if elapsed<30 and not fast_up:return
            limit=16 if fast_up else 2
            session['difficulty']=max(session['minimum'],min(session['maximum'],max(old*.5,min(old*limit,desired))))
            session['retarget_at']=now;session['interval_shares']=0;session['interval_work']=0
            session['diff_changed']=abs(session['difficulty']-old)>old*.2
            if not session['diff_changed']:session['difficulty']=old

    async def send(self,session,messages):
            async with session['write_lock']:
                for message in messages:session['writer'].write((json.dumps(message,allow_nan=False)+'\n').encode())
                await asyncio.wait_for(session['writer'].drain(),5)

    async def handle(self,reader,writer,profile):
            if len(self.clients)>=128 or not self.ready:writer.close();return
            sid=secrets.token_hex(12);policy=PROFILES[profile];session={'writer':writer,'write_lock':asyncio.Lock(),'en':secrets.token_bytes(4),'jobs':collections.OrderedDict(),'subscribed':False,'profile':profile,'difficulty':float(policy['start']),'minimum':float(policy['minimum']),'maximum':float(policy['maximum']),'accepted':0,'rejected':0};self.clients[sid]=session
            started=time.monotonic();window=started;requests=0
            try:
                while not self.closing:
                    try:line=await asyncio.wait_for(reader.readline(),10)
                    except asyncio.TimeoutError:
                        # A transport TimeoutError is cached by StreamReader and
                        # raised immediately on every later read. It is not an
                        # idle deadline: retrying it spins without yielding.
                        if reader.exception() is not None:break
                        if not session.get('auth') and time.monotonic()-started>30:break
                        continue
                    if not line:break
                    if len(line)>16384:break
                    now=time.monotonic()
                    if now-window>1:window=now;requests=0
                    requests+=1
                    if requests>100:break
                    request=json.loads(line)
                    if not isinstance(request,dict):break
                    method=request.get('method');params=request.get('params',[]);result=False;error=None
                    if not isinstance(params,list):raise ValueError('invalid params')
                    if method=='mining.subscribe':session['subscribed']=True;result=self.subscribe(session,sid)
                    elif method=='mining.extranonce.subscribe':result=params==[]
                    elif method=='mining.authorize':
                        session['authorization_attempts']=session.get('authorization_attempts',0)+1
                        if session['authorization_attempts']>3:break
                        try:result=await self.authorize(session,params)
                        except Exception:result=False
                    elif method=='mining.submit':
                        result,reason=await self.submit(session,params)
                        if not result:error=[self.submission_error_code(reason),reason,None]
                    elif method=='mining.configure':result=self.configure(session,params)
                    else:error=[20,'unsupported_method',None]
                    await self.send(session,[{'id':request.get('id'),'result':result,'error':error}])
                    if method=='mining.extranonce.subscribe' and result:await self.send(session,self.extranonce_notifications(session))
                    if method=='mining.authorize' and result:await self.issue(session)
            except (OSError,ValueError,asyncio.TimeoutError,ConnectionError):pass
            finally:
                task=session.get('issue_task')
                if task is not None:task.cancel()
                self.clients.pop(sid,None);writer.close();self.status()
