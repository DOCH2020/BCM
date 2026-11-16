"""Two-node wallet-disabled SHA256d test in a private network namespace."""
import asyncio,base64,json,os,pathlib,subprocess,sys,tempfile,time,urllib.request,urllib.error
from decimal import Decimal
from dataclasses import replace
sys.path.insert(0,sys.argv[1])
from bcm import btc_solo_builder as B
from bcm.btc_transport import Payout,PROFILES
from bcm.btc_solo_runtime import Runtime

def rpc(port,method,params=[]):
 q=urllib.request.Request('http://127.0.0.1:'+str(port),data=json.dumps({'id':1,'method':method,'params':params}).encode(),headers={'Authorization':'Basic '+base64.b64encode(b'fixture:fixture').decode()})
 try:
  with urllib.request.urlopen(q,timeout=10) as r:d=json.load(r)
 except urllib.error.HTTPError as e:d=json.load(e)
 if d.get('error'):raise ValueError(str(d['error']))
 return d['result']
def wait(fn):
 for _ in range(200):
  try:
   if fn():return
  except Exception:pass
  time.sleep(.1)
 raise RuntimeError('readiness deadline')
assert os.geteuid()!=0
assert pathlib.Path('/opt/bcm/src/bcm/btc_solo_runtime.py').exists()
processes=[]
with tempfile.TemporaryDirectory(prefix='dgb-sha-private-') as folder:
 root=pathlib.Path(folder)
 try:
  for i in [0,1]:
   path=root/str(i);path.mkdir();conf=path/'empty.conf';conf.write_text('')
   args=['/usr/local/bin/bitcoind','-regtest','-prune='+('10240' if i==0 else '0'),'-server=1','-disablewallet=1','-listen=1','-bind=127.0.0.1','-port='+str(39531+i),'-connect=0','-dnsseed=0','-discover=0','-datadir='+str(path),'-conf='+str(conf),'-dbcache=16','-maxmempool=5','-par=1','-rpcbind=127.0.0.1','-rpcallowip=127.0.0.1','-rpcport='+str(39431+i),'-rpcuser=fixture','-rpcpassword=fixture','-printtoconsole=0']
   processes.append(subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL));wait(lambda:rpc(39431+i,'getblockchaininfo')['chain']=='regtest')
  rpc(39432,'generatetodescriptor',[100,'raw(51)',10000]);rpc(39431,'addnode',['127.0.0.1:39532','onetry']);wait(lambda:rpc(39431,'getblockcount')==100)
  async def test():
   config={'network':'regtest','state_dir':str(root/'engine'),'bind':'127.0.0.1','ports':{'low':0},'fees':{'btc':{'address':'btcFeeFixture1111','script':'52'}}}
   def backend(coin,method,args):
    assert coin=='btc'
    if method=='validateaddress':return {'isvalid':args[0] in ['btcFeeFixture1111','btcMinerFixture11'],'scriptPubKey':'52' if 'Fee' in args[0] else '51'}
    return rpc(39431,method,args)
   runtime=Runtime(config,backend);await runtime.initialize();assert runtime.ready
   PROFILES['low']={'start':1e-10,'minimum':1e-12,'maximum':1}
   server=await asyncio.start_server(lambda r,w:runtime.handle(r,w,'low'),'127.0.0.1',0)
   reader,writer=await asyncio.open_connection('127.0.0.1',server.sockets[0].getsockname()[1])
   notifications=[]
   async def ask(i,method,params):
    writer.write((json.dumps({'id':i,'method':method,'params':params})+'\n').encode());await writer.drain()
    while True:
     m=json.loads(await asyncio.wait_for(reader.readline(),10))
     if m.get('id')==i:return m
     notifications.append(m)
   configured=await ask(0,'mining.configure',[['version-rolling'],{'version-rolling.mask':'1fffe000','version-rolling.min-bit-count':2}]);assert configured['result']['version-rolling'] is True
   subscription=(await ask(1,'mining.subscribe',['ASIC/fixture']))['result'];assert subscription[2]==8
   assert [x[0] for x in subscription[0]]==['mining.set_difficulty','mining.notify']
   assert (await ask(2,'mining.extranonce.subscribe',[]))['result']
   user='btcMinerFixture11.ASIC';assert (await ask(3,'mining.authorize',[user,'x']))['result'] is True
   extra=next(m for m in notifications if m.get('method')=='mining.set_extranonce');assert extra['params']==subscription[1:]
   diff=json.loads(await reader.readline());notice=json.loads(await reader.readline());assert notice['params'][-1] is True
   session=next(iter(runtime.clients.values()));job_id=notice['params'][0];assert len(job_id)==8;job=replace(session['jobs'][job_id][0],parent_version=(session['jobs'][job_id][0].parent_version&~session['version_mask'])|0x00100000)
   original_auth=session['auth']
   for _ in range(5):assert await runtime.authorize(session,[user,'x']) is True
   assert await runtime.authorize(session,[user,'wrong-password']) is False
   assert await runtime.authorize(session,['anotherMinerAddress.worker','x']) is False
   assert session['auth']==original_auth
   await runtime.issue(session);d2=json.loads(await reader.readline());n2=json.loads(await reader.readline());assert n2['params'][-1] is False
   for nonce in range(10000):
    block,proof=B.assemble(job,session['en'],bytes(8),job.parent_time,nonce)
    if proof['candidate']:break
   else:raise RuntimeError('PoW bound')
   for port in [39431,39432]:assert rpc(port,'getblocktemplate',[{'mode':'proposal','data':block.hex(),'rules':['segwit']}]) is None
   params=[user,job_id,'0000000000000000',f'{job.parent_time:08x}',f'{nonce:08x}','00100000']
   diagnostic=await runtime.diagnose_unknown_job(session,[user,'unknown-id']+params[2:]);assert job_id in diagnostic['matching_local_jobs']
   assert runtime.db.execute('SELECT count(*) FROM candidates').fetchone()[0]==0
   assert session['accepted']==0
   result=await ask(4,'mining.submit',params);assert result['result'] is True,result
   duplicate=await ask(5,'mining.submit',params);assert duplicate['result'] is False and duplicate['error'][:2]==[22,'duplicate']
   unknown=await ask(55,'mining.submit',[user,'not-a-known-job','0000000000000000',f'{job.parent_time:08x}','00000000']);assert unknown['result'] is False and unknown['error'][:2]==[21,'unknown_job']
   wait(lambda:rpc(39432,'getblockcount')==101)
   decoded=rpc(39431,'getblock',[proof['hash'],2]);outs=decoded['tx'][0]['vout'];assert len(outs)==2 and int(Decimal(str(outs[0]['value']))*10**8)==sum(job.payouts) and job.payouts[1]==0
   assert runtime.db.execute('SELECT result FROM candidates').fetchone()[0]=='null'
   await runtime.tick();stale=await ask(6,'mining.submit',[user,job_id,'0100000000000000',f'{job.parent_time:08x}','00000000']);assert stale['result'] is False and stale['error'][:2]==[21,'stale']
   writer.close();await writer.wait_closed();await asyncio.sleep(.1);server.close();await server.wait_closed()
   if runtime.metrics_task:await runtime.metrics_task
   assert runtime.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';runtime.db.close()
   restored=Runtime(config,backend);assert restored.db.execute('SELECT count(*) FROM candidates').fetchone()[0]==1;restored.db.close()
   return {'proposal_both_nodes':True,'sha256_block_accepted':True,'coinbase_100_0':True,'stratum_auth_and_extranonce':True,'extranonce_synchronization':True,'distinct_rejection_codes':True,'bip310_rolled_version_block_accepted':True,'clean_jobs_boundaries':True,'accepted_share':True,'duplicate_and_stale_rejected':True,'durable_candidate':True}
  print(json.dumps({'passed':True,'private_network':True,'linux_image':True,'prune_target_mib':10240,'mainnet_blocks_submitted':False,'tests':asyncio.run(test())}))
 finally:
  for p in processes:p.terminate()
  for p in processes:
   try:p.wait(timeout=15)
   except subprocess.TimeoutExpired:p.kill();p.wait()
