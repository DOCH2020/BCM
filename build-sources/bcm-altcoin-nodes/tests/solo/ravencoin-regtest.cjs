const assert=require('node:assert/strict');
const net=require('node:net');
const fs=require('node:fs');
const {bcmAuthorization}=require('/app/dist/bcm-status.js');
const {LocalRpc}=require('/app/dist/local-rpc.js');
const {KawpowPool}=require('/app/dist/kawpow-pool.js');
const {TemplateProvider}=require('/app/dist/template-provider.js');
const {SeedProvider}=require('/app/dist/seed-provider.js');
const {RegtestPool}=require('/app/dist/regtest-pool.js');
const addon=require('/app/native/kawpow.node');
const address='mo9ncXisMeAoXwqcV5EWuyncbmCcQN4rVs';
const wait=async(predicate)=>{const until=Date.now()+20000;while(!await predicate()){if(Date.now()>until)throw Error('test timeout');await new Promise(r=>setTimeout(r,100))}};
(async()=>{
  const rpc=new LocalRpc(18766,'bcm-regtest:offline-test');
  let state;
  await wait(async()=>{try {state=await rpc.call('getblockchaininfo');return true}catch{return false}});
  assert.equal(state.chain,'regtest'); assert.equal(state.blocks,0);
  const verifier=new KawpowPool('/app/native/kawpow.node');
  const config='/tmp/rvn-solo-regtest.json';
  fs.writeFileSync(config,JSON.stringify({address,miner_password:'x'}),{mode:0o600});
  const authorize=bcmAuthorization(address,config);
  assert.equal(authorize(address,'incorrect'),false);
  const pool=new RegtestPool(rpc,verifier,new TemplateProvider(),new SeedProvider('/app/native/kawpow.node'),
    address,undefined,Date.now,undefined,'regtest',{directCoinbase:true,authorize});
  let sock;
  try {
    await pool.refresh();
    await new Promise(resolve=>pool.listen(0,resolve));
    sock=net.connect(pool.port(),'127.0.0.1'); let buffer=''; const lines=[];
    sock.on('data',data=>{buffer+=data;let at;while((at=buffer.indexOf('\n'))>=0){lines.push(JSON.parse(buffer.slice(0,at)));buffer=buffer.slice(at+1)}});
    const send=(id,method,params)=>sock.write(JSON.stringify({id,method,params})+'\n');
    send(1,'mining.subscribe',[]); send(2,'mining.authorize',[address+'.bcm','x']);
    await wait(()=>lines.some(x=>x.method==='mining.notify'));
    const [job,header,,target,,height]=lines.find(x=>x.method==='mining.notify').params;
    const prefix=lines.find(x=>x.id===1).result[1];
    let solved;
    for(let i=0;i<500;i++) {
      const nonce=prefix+i.toString(16).padStart(12,'0');
      const proof=addon.hash(header,nonce,height);
      if(BigInt('0x'+proof.finalHash)<=BigInt('0x'+target)){solved={nonce,mix:proof.mixHash};break}
    }
    assert.ok(solved);
    send(3,'mining.submit',[address+'.bcm',job,'0x'+solved.nonce,'0x'+header,'0x'+solved.mix]);
    await wait(()=>lines.some(x=>x.id===3));
    assert.equal(lines.find(x=>x.id===3).result,true);
    await wait(async()=> (await rpc.call('getblockcount'))===1);
    const hash=await rpc.call('getblockhash',[1]);
    const block=await rpc.call('getblock',[hash,2]);
    const outputs=block.tx[0].vout;
    assert.equal(outputs.length,2);
    assert.equal(outputs[0].scriptPubKey.addresses[0],address);
    assert.equal(outputs[1].value,0);
    console.log('Ravencoin native KawPoW share accepted; direct coinbase has one miner output plus the zero-value witness commitment');
  } finally {sock?.destroy();pool.close();verifier.close()}
})().catch(error=>{console.error(error);process.exitCode=1})
