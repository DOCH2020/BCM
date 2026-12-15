"""Independent SHA256d SOLO runtime. Reuses bounded Stratum transport, not Scrypt work."""
import asyncio,collections,json,pathlib,re,secrets,time,os,socket,signal
from dataclasses import replace
from bcm.btc_transport import Transport,RPC,Payout,atomic,PROFILES
from bcm import btc_solo_builder as B
DIFF1=B.target(0x1d00ffff)

class Runtime(Transport):
    coin = 'btc'
    builder = B
    template_request = {'rules': ['segwit']}
    refresh_interval = .5
    retained_jobs = 32

    def __init__(self,config,backend=None):
        super().__init__(config,backend or RPC(config))
        self.tip_changed=asyncio.Event()

    async def watch_tip(self,endpoint='tcp://127.0.0.1:28338'):
        """Local node notifications bypass the fallback template polling delay."""
        import zmq
        import zmq.asyncio
        context=zmq.asyncio.Context()
        subscriber=context.socket(zmq.SUB)
        subscriber.setsockopt(zmq.SUBSCRIBE,b'hashblock')
        subscriber.setsockopt(zmq.RCVHWM,8)
        subscriber.connect(endpoint)
        try:
            while True:
                await subscriber.recv_multipart()
                self.ready=False
                self.last_sync_check=0
                self.tip_changed.set()
        finally:
            subscriber.close(linger=0)
            context.term()

    async def serve(self):
        await self.initialize()
        if not self.ready:raise RuntimeError('initial readiness failed')
        stop=asyncio.Event();loop=asyncio.get_running_loop()
        def shutdown():stop.set();self.tip_changed.set()
        for sig in [signal.SIGTERM,signal.SIGINT]:loop.add_signal_handler(sig,shutdown)
        watcher=asyncio.create_task(self.watch_tip())
        try:
            for profile,port in self.config['ports'].items():
                self.servers.append(await asyncio.start_server(lambda r,w,p=profile:self.handle(r,w,p),self.config['bind'],port,limit=16385,backlog=128))
            while not stop.is_set():
                self.tip_changed.clear()
                await self.tick()
                # New blocks wake immediately. Polling repairs lost ZMQ messages.
                try:await asyncio.wait_for(self.tip_changed.wait(),self.refresh_interval)
                except asyncio.TimeoutError:pass
                if watcher.done():watcher.result()
        finally:
            self.closing=True;self.ready=False
            for server in self.servers:server.close();await server.wait_closed()
            tasks=[watcher]+[s['issue_task'] for s in self.clients.values() if s.get('issue_task') is not None]
            if self.metrics_task is not None:tasks.append(self.metrics_task)
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            for session in list(self.clients.values()):session['writer'].close()
            self.status();self.db.close()

    async def handle(self,reader,writer,profile):
        sock=writer.get_extra_info('socket')
        if sock is not None:
            sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
        writer.transport.set_write_buffer_limits(high=32768,low=8192)
        # Dedicated process: transport policies use SHA256 Stratum difficulty units.
        PROFILES['low']['maximum']=50000000
        PROFILES['high']={'start':1048576,'minimum':1048576,'maximum':50000000}
        return await super().handle(reader,writer,profile)

    extranonce2_size=8
    def subscribe(self,session,sid):
        return [[['mining.set_difficulty',sid],['mining.notify',sid]],session['en'].hex(),self.extranonce2_size]

    def extranonce_notifications(self,session):
        return [{'id':None,'method':'mining.set_extranonce','params':[session['en'].hex(),self.extranonce2_size]}]

    def submission_error_code(self,reason):
        return {'unknown_job':21,'stale':21,'duplicate':22,'low_difficulty':23,'unauthorized':24}.get(reason,20)

    async def verify_chain(self):
        info=await self.call(self.coin,'getblockchaininfo')
        network=self.config.get('network','main')
        if info.get('chain')!=network or info.get('initialblockdownload') is not False or info['blocks']!=info['headers']:
            raise ValueError('node_not_synced')
        if network=='main' and await self.call(self.coin,'getblockhash',[0])!='000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f':
            raise ValueError('wrong_bitcoin_genesis')

    async def initialize(self):
        fee=self.config['fees'][self.coin]
        if await self.validate(self.coin,fee['address'])!=fee['script']:raise ValueError('fee mismatch')
        await self.tick()
        if not self.ready:return
        for coin,hash_,block,payout in self.db.execute('SELECT coin,hash,block,payout FROM candidates WHERE result IS NULL').fetchall():
            saved=json.loads(payout)
            if coin!=self.coin or saved.get('fee_script')!=fee['script']:raise ValueError('candidate payout policy changed')
            result=await self.call(self.coin,'submitblock',[block]);self.db.execute('UPDATE candidates SET result=? WHERE coin=? AND hash=?',(json.dumps(result),coin,hash_));self.db.commit()

    async def tick(self):
        try:
            if time.time()-self.last_sync_check>=15:
                await self.verify_chain()
                self.last_sync_check=time.time()
            template=await self.call(self.coin,'getblocktemplate',[self.template_request])
            fee=self.config['fees'][self.coin];auth=Payout(self.coin,fee['address'],fee['script'],fee['address'],fee['script'])
            await asyncio.to_thread(self.builder.prepare,template,auth)
            now=time.time();changed=self.templates is None or template['previousblockhash']!=self.templates[0]['previousblockhash']
            self.templates=(template,);self.observed=now;self.ready=True;self.reason=None
            for session in list(self.clients.values()):
                if not session.get('auth'):continue
                self.adjust(session)
                diff_changed=session.pop('diff_changed',False)
                if changed or now-session.get('last_job',0)>15 or diff_changed:self.queue_issue(session)
            if (not self.node_metrics or now-self.node_metrics.get('at',0)>60) and (self.metrics_task is None or self.metrics_task.done()):self.metrics_task=asyncio.create_task(self.refresh_metrics())
        except Exception as error:self.last_sync_check=0;self.ready=False;self.reason=type(error).__name__;self.log({'event':'readiness_error','type':type(error).__name__})
        self.status()

    async def refresh_metrics(self):
        try:
            peers,rate=await asyncio.gather(self.call(self.coin,'getconnectioncount'),self.call(self.coin,'getnetworkhashps',[120,-1]))
            self.node_metrics={'at':time.time(),self.coin:{'peers':peers,'networkHashrate':rate}}
            for hash_, in self.db.execute("SELECT hash FROM candidates WHERE result='null'").fetchall():
                header=await self.call(self.coin,'getblockheader',[hash_]);self.db.execute('UPDATE candidates SET confirmations=? WHERE coin=? AND hash=?',(header['confirmations'],self.coin,hash_))
            self.db.commit()
        except Exception:pass

    def configure(self,session,params):
        if len(params)!=2 or not isinstance(params[0],list) or not all(isinstance(x,str) for x in params[0]) or not isinstance(params[1],dict):return {'version-rolling':False}
        extensions,options=params;result={name:False for name in extensions}
        if 'version-rolling' not in extensions:return result
        requested=options.get('version-rolling.mask','ffffffff');minimum=options.get('version-rolling.min-bit-count',0)
        if not isinstance(requested,str) or not re.fullmatch('[0-9a-fA-F]{8}',requested) or type(minimum) is not int or not 0<=minimum<=32:return result
        required=int(self.templates[0].get('vbrequired',0)) if self.templates else 0
        mask=int(requested,16)&0x1fffe000&~required
        if not mask or bin(mask).count('1')<minimum or (session.get('version_mask') is not None and mask!=session['version_mask']):return result
        session['version_mask']=mask;result.update({'version-rolling':True,'version-rolling.mask':f'{mask:08x}'})
        self.log({'event':'protocol_configured','version_rolling':True,'mask':f'{mask:08x}'})
        return result

    async def authorize(self,session,params):
        def deny(reason):
            self.log({'event':'authorization_rejected','reason':reason,'subscribed':bool(session.get('subscribed')),'already_authorized':bool(session.get('auth'))})
            return False
        if not session['subscribed']:return deny('subscribe_required')
        if len(params)!=2:return deny('parameter_count')
        user,password=params
        if not isinstance(user,str) or not isinstance(password,str) or len(user)>180 or len(password)>128:return deny('credential_shape')
        if session.get('auth'):
            # Rental relays can repeat authorization after setting up a worker.
            # Only an identical identity/password is idempotent; never switch payout.
            if session.get('authorization_key')!=(user,password):return deny('authorized_identity_change')
            session['authorization_attempts']=0
            return True
        address,dot,worker=user.rpartition('.')
        if not dot or not re.fullmatch('[A-Za-z0-9]{14,128}',address) or not re.fullmatch('[A-Za-z0-9_-]{1,32}',worker):return deny('worker_format')
        try:script=await self.validate(self.coin,address)
        except ValueError:return deny('address_validation')
        if password!='x':
            hint=re.fullmatch(r'd=([0-9]+(?:\.[0-9]+)?)(?:,md=([0-9]+(?:\.[0-9]+)?))?',password)
            if not hint:return deny('password_format')
            start=float(hint[1]);floor=float(hint[2]) if hint[2] else session['minimum']
            if not session['minimum']<=floor<=start<=session['maximum']:return deny('difficulty_hint_range')
            session['difficulty']=start;session['minimum']=floor
        fee=self.config['fees'][self.coin];session.update(auth=Payout(self.coin,address,script,fee['address'],fee['script']),username=user,address=address,worker=worker,retarget_at=time.monotonic(),interval_shares=0,interval_work=0,authorization_key=(user,password),authorization_attempts=0)
        self.log({'event':'authorized','worker':worker,'profile':session['profile'],'extranonce2_size':self.extranonce2_size,'version_rolling':bool(session.get('version_mask'))});return True

    async def issue(self,session):
        async with session.setdefault('issue_lock',asyncio.Lock()):
            if not self.ready or time.time()-self.observed>15:return
            for _ in range(3):
                template=self.templates[0];job=await asyncio.to_thread(self.builder.prepare,template,session['auth'])
                if template['previousblockhash']==self.templates[0]['previousblockhash']:break
            else:return
            if not self.ready or time.time()-self.observed>15:return
            # Fixed 32-bit hexadecimal IDs match conventional SHA256 pool jobs.
            job_id=secrets.token_hex(4)
            while job_id in session['jobs']:job_id=secrets.token_hex(4)
            difficulty=session['difficulty'];clean=session.pop('force_clean',False) or session.get('last_parent')!=template['previousblockhash']
            session['jobs'][job_id]=(job,template,difficulty,time.time(),set())
            while len(session['jobs'])>self.retained_jobs:session['jobs'].popitem(last=False)
            previous=b''.join(job.parent_previous[i:i+4][::-1] for i in range(0,32,4))
            await self.send(session,[{'id':None,'method':'mining.set_difficulty','params':[difficulty]},{'id':None,'method':'mining.notify','params':[job_id,previous.hex(),job.cb1.hex(),job.cb2.hex(),[x.hex() for x in job.branch],f'{job.parent_version:08x}',f'{job.parent_bits:08x}',f'{job.parent_time:08x}',clean]}])
            session['last_job']=time.time();session['last_parent']=template['previousblockhash']

    async def diagnose_unknown_job(self,session,params):
        # Bounded proof-only diagnosis. Never credits work, journals or submits blocks.
        now=time.monotonic()
        if now<session.get('next_job_diagnostic',0):return None
        session['next_job_diagnostic']=now+10
        if len(params) not in (5,6) or not re.fullmatch('[0-9a-fA-F]{16}',params[2]) or not all(re.fullmatch('[0-9a-fA-F]{8}',v) for v in params[3:]):return {'valid_shape':False}
        mask=session.get('version_mask',0);bits=int(params[5],16) if len(params)==6 else None
        if bits is not None and (not mask or bits&~mask):return {'valid_version':False}
        jobs=list(session['jobs'].items())[-8:];parent=self.templates[0]['previousblockhash'] if self.templates else None
        def check():
            checked=0;matches=[]
            for identifier,(job,template,difficulty,created,_) in jobs:
                if time.time()-created>60 or template['previousblockhash']!=parent:continue
                if bits is not None:job=replace(job,parent_version=(job.parent_version&~mask)|(bits&mask))
                try:
                    _,proof=self.builder.assemble(job,session['en'],bytes.fromhex(params[2]),int(params[3],16),int(params[4],16),candidate_only=True);checked+=1
                    if proof['value']<=int(DIFF1/difficulty):matches.append(identifier)
                except ValueError:pass
            return {'checked_local_jobs':checked,'matching_local_jobs':matches}
        return await asyncio.to_thread(check)

    async def submit(self,session,params):
        reason='malformed';accepted=False;proof=None;difficulty=None;stale_detail=None
        if not session.get('auth'):reason='unauthorized'
        elif not isinstance(params,list) or len(params) not in (5,6) or not all(isinstance(v,str) for v in params):pass
        elif params[0]!=session['username']:reason='worker_mismatch'
        elif params[1] not in session['jobs']:reason='unknown_job'
        elif not re.fullmatch('[0-9a-fA-F]{'+str(self.extranonce2_size*2)+'}',params[2]) or not all(re.fullmatch('[0-9a-fA-F]{8}',v) for v in params[3:]):pass
        else:
            job,template,difficulty,created,seen=session['jobs'][params[1]];key=tuple(v.lower() for v in params[2:])
            if not self.ready or time.time()-self.observed>15:stale_detail='gate_not_ready'
            elif time.time()-created>60:stale_detail='job_expired'
            elif template['previousblockhash']!=self.templates[0]['previousblockhash']:stale_detail='parent_changed'
            if stale_detail:reason='stale'
            elif key in seen:reason='duplicate'
            elif len(seen)>=4096:reason='job_share_limit'
            else:
                seen.add(key)
                try:
                    if len(params)==6:
                        mask=session.get('version_mask',0);bits=int(params[5],16)
                        if not mask or bits&~mask:raise ValueError('unnegotiated version bits')
                        version=(job.parent_version&~mask)|(bits&mask)
                        required=int(template.get('vbrequired',0))
                        if version&required!=required:raise ValueError('reserved version bits changed')
                        job=replace(job,parent_version=version)
                    block,proof=await asyncio.to_thread(self.builder.assemble,job,session['en'],bytes.fromhex(params[2]),int(params[3],16),int(params[4],16),candidate_only=True)
                    accepted=proof['value']<=int(DIFF1/difficulty);reason='accepted' if accepted else 'low_difficulty'
                    if proof['candidate'] and template['previousblockhash']==self.templates[0]['previousblockhash']:
                        payout=session['auth'];values={'miner_units':job.payouts[0],'fee_units':job.payouts[1],'miner_script':payout.miner_script,'fee_script':payout.fee_script,'address':session['address'],'worker':session['worker']}
                        self.db.execute('INSERT OR IGNORE INTO candidates(coin,hash,created,height,block,payout,result) VALUES(?,?,?,?,?,?,NULL)',(self.coin,proof['hash'],time.time(),template['height'],block.hex(),json.dumps(values)));self.db.commit()
                        try:
                            result=await self.call(self.coin,'submitblock',[block.hex()]);self.db.execute('UPDATE candidates SET result=? WHERE coin=? AND hash=?',(json.dumps(result),self.coin,proof['hash']));self.db.commit();self.log({'event':'candidate_result','coin':self.coin,'hash':proof['hash'],'result':result})
                        except Exception:self.log({'event':'candidate_rpc_failed','coin':self.coin,'hash':proof['hash']})
                except ValueError:reason='invalid_share'
        session['accepted' if accepted else 'rejected']+=1;self.counts['accepted' if accepted else 'rejected']+=1
        if accepted:
            session['interval_shares']+=1;session['interval_work']=session.get('interval_work',0)+difficulty
        event={'event':'share','accepted':accepted,'reason':reason,'stale_detail':stale_detail,'worker':session.get('worker'),'address':session.get('address'),'profile':session['profile'],'difficulty':difficulty,'share_difficulty_network':DIFF1/max(1,proof['value']) if proof else None}
        if reason in ('malformed','unknown_job') and isinstance(params,list):event['submit_shape']={'count':len(params),'types':[type(v).__name__ for v in params],'lengths':[len(v) if isinstance(v,str) else None for v in params]}
        if reason=='unknown_job':
            supplied=params[1]
            event['job_diagnostic']={'known_jobs':len(session['jobs']),'submitted_id_length':len(supplied),'case_match':supplied.lower() in session['jobs'],'another_param_matches':any(v in session['jobs'] for v in params),'reversed_match':bytes.fromhex(supplied)[::-1].hex() in session['jobs'] if re.fullmatch('[0-9a-fA-F]{4,8}',supplied) and len(supplied)%2==0 else False,'other_session_match':any(supplied in c['jobs'] for c in self.clients.values() if c is not session),'decimal_match':any(str(int(k,16))==supplied for k in session['jobs'])}
            # Only bounded hexadecimal job metadata; never log submission payloads.
            if re.fullmatch('[A-Za-z0-9:_-]{1,16}',supplied):event['job_diagnostic'].update(submitted_job_id=supplied,issued_job_ids=list(session['jobs'])[-12:])
            proof_diagnostic=await self.diagnose_unknown_job(session,params)
            if proof_diagnostic is not None:event['job_diagnostic']['proof_check']=proof_diagnostic
            # A relay may retain a job from a replaced connection. Reject the
            # unknown work, then explicitly invalidate its cache with fresh work.
            # Bound refreshes independently of the submission/request rate.
            now=time.monotonic()
            if self.ready and time.time()-self.observed<=15 and now>=session.get('next_clean_resync',0):
                session['next_clean_resync']=now+30;session['force_clean']=True
                self.queue_issue(session);event['clean_resync_queued']=True
        self.log(event);self.status();return accepted,reason

    def status(self):
        now=time.monotonic()
        if not self.closing and self.ready==getattr(self,'_status_ready',None) and now-getattr(self,'_status_at',0)<.5:return
        self._status_at=now;self._status_ready=self.ready
        workers=[{k:s.get(k) for k in ['address','worker','profile','difficulty','minimum','accepted','rejected']} for s in self.clients.values() if s.get('auth')]
        nodes={}
        if self.templates:
            t=self.templates[0];nodes={self.coin:{'rpcAvailable':self.ready,'synced':self.ready,'templateReady':self.ready,'blocks':t['height']-1,'headers':t['height']-1,'difficulty':DIFF1/B.target(int(t['bits'],16)),'blockReward':t['coinbasevalue']/1e8,**self.node_metrics.get(self.coin,{})}}
        atomic(self.directory/'status.json',{'generated_at':time.time(),'source_at':self.observed,'network':self.config.get('network','main'),'algorithm':'sha256d','gate_ready':self.ready and time.time()-self.observed<=15,'reason':self.reason,'pid':os.getpid(),'workers':workers,'counters':self.counts,'nodes':nodes,'ports':self.config['ports'],'custody':'direct_coinbase_100_0','wallet_payouts_enabled':False})

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--config',type=pathlib.Path,required=True);c=json.loads(p.parse_args().config.read_text())
    if c.get('enabled') is not True or c.get('network')!='main':raise ValueError('explicit mainnet activation required')
    asyncio.run(Runtime(c).serve())
