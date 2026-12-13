'use strict';
const $=id=>document.getElementById(id);
let selectedAddress=new URLSearchParams(location.search).get('address')||'',scopeInitialized=new URLSearchParams(location.search).get('view')==='pool'||!!selectedAddress,lastSnapshot=null;
const workerName=name=>{
 const value=String(name||''),isWallet=s=>/^(?:(?:btc1|bc1|tb1|bcrt1)[a-z0-9]{20,90}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$/i.test(s);
 const dot=value.indexOf('.'),address=dot>=0?value.slice(0,dot):value,rig=dot>=0?value.slice(dot+1):'';
 if(isWallet(address)&&rig)return rig;
 return isWallet(address)?address.slice(0,8)+'…'+address.slice(-6):value;
};
let theme='dark';try{theme=localStorage.getItem('bcm-btc-theme')==='light'?'light':'dark'}catch{}
function setTheme(){document.documentElement.dataset.theme=theme;$('theme').textContent=theme==='dark'?'Light mode':'Dark mode';$('theme').setAttribute('aria-label','Switch to '+(theme==='dark'?'light':'dark')+' theme')}
setTheme();$('theme').onclick=()=>{theme=theme==='dark'?'light':'dark';setTheme();try{localStorage.setItem('bcm-btc-theme',theme)}catch{}};
const number=n=>n==null?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:2});
function workerLatency(d,w){
 const source=String(w.latency_source||''),now=d.server_time||d.generated_at;
 if(!d.fresh)return {text:'Stale',title:'Dashboard telemetry is stale; no current latency reading.'};
 if(w.latency_ms!=null){
  if(typeof w.latency_ms!=='number'||!Number.isFinite(w.latency_ms)||w.latency_ms<0||!Number.isFinite(w.latency_at)||!Number.isFinite(now)||now-w.latency_at<0||now-w.latency_at>=30)return {text:'Stale',title:'No pool-latency sample received within the last 30 seconds.'};
  return {text:number(w.latency_ms)+' ms',title:'Miner-reported pool response time; not dashboard refresh time.'};
 }
 if(/LuxOS API|API does not expose pool latency/.test(source))return {text:'Unsupported',title:'This miner API does not expose pool latency. A network ping would measure something different.'};
 if(/Multiple devices/.test(source))return {text:'Name conflict',title:'Multiple devices use this worker name; latency cannot be assigned reliably.'};
 return {text:'Not reported',title:'No fresh miner-reported pool latency is available for this worker. Remote workers need a supported telemetry source.'};
}
function rate(n){if(n==null)return '—';for(const [d,u] of [[1e18,'EH/s'],[1e15,'PH/s'],[1e12,'TH/s'],[1e9,'GH/s'],[1e6,'MH/s'],[1e3,'kH/s']])if(n>=d)return number(n/d)+' '+u;return number(n)+' H/s'}
const storage=n=>n==null?'—':number(n/1e9)+' GB';
const when=n=>n?new Date(n*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const estimateNumber=n=>n==null?'—':Number(n).toLocaleString('en-US',{maximumSignificantDigits:4});
function text(id,value){const target=$(id);if(target&&target.textContent!==String(value))target.textContent=value}
function rateCard(id,value){const target=$(id),formatted=rate(value);target.replaceChildren();const split=formatted.lastIndexOf(' '),amount=document.createElement('span');amount.className='metric-amount';amount.textContent=split<0?formatted:formatted.slice(0,split);target.append(amount);if(split>=0){const unit=document.createElement('span');unit.className='metric-unit';unit.textContent=formatted.slice(split+1);target.append(document.createTextNode(' '),unit)}target.title=formatted}
function row(parent,values,classes=[]){const tr=document.createElement('tr');values.forEach((v,i)=>{const td=document.createElement('td');td.textContent=v;td.className=classes[i]||'';tr.append(td)});parent.append(tr)}
function emptyTable(id,message,cols){const target=$(id);target.replaceChildren();const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=cols;td.className='empty';td.textContent=message;tr.append(td);target.append(tr)}
// Retain live worker elements and their positions across telemetry refreshes.
function patchWorkerElement(current,next){
 if(current.nodeType===3){if(current.nodeValue!==next.nodeValue)current.nodeValue=next.nodeValue;return}
 for(const attr of [...current.attributes])if(!next.hasAttribute(attr.name))current.removeAttribute(attr.name);
 for(const attr of next.attributes)if(current.getAttribute(attr.name)!==attr.value)current.setAttribute(attr.name,attr.value);
 for(let i=0;i<next.childNodes.length;i++){
  const a=current.childNodes[i],b=next.childNodes[i];
  if(!a)current.append(b.cloneNode(true));
  else if(a.nodeType!==b.nodeType||a.nodeName!==b.nodeName)a.replaceWith(b.cloneNode(true));
  else patchWorkerElement(a,b);
 }
 while(current.childNodes.length>next.childNodes.length)current.lastChild.remove();
}
function reconcileWorkers(root,cards){
 const remaining=new Map(cards.map(n=>[n.dataset.workerName,n]));
 for(const node of [...root.children]){
  const next=remaining.get(node.dataset.workerName);
  if(next&&node.dataset.workerName){patchWorkerElement(node,next);remaining.delete(node.dataset.workerName)}
  else node.remove();
 }
 for(const node of remaining.values())root.append(node);
}
const energyArena=$('sniper-progress'),energyEffect=$('sniper-explosion');
let energyInView=true;const visibilityPausedAnimations=new Set();
function syncEnergyVisibility(){
 const pause=document.hidden||!energyInView;
 for(const animation of energyArena.getAnimations({subtree:true})){
  if(pause&&animation.playState==='running'){animation.pause();visibilityPausedAnimations.add(animation)}
  else if(!pause&&visibilityPausedAnimations.has(animation)){animation.play();visibilityPausedAnimations.delete(animation)}
 }
 for(const animation of visibilityPausedAnimations)if(animation.playState==='idle'||animation.playState==='finished')visibilityPausedAnimations.delete(animation);
}
new IntersectionObserver(entries=>{energyInView=entries[0].isIntersecting;syncEnergyVisibility()}).observe(energyArena);
document.addEventListener('visibilitychange',syncEnergyVisibility);
window.addEventListener('btc-telemetry',syncEnergyVisibility);
let energyCurrent=null,energyBurstTimer=null,energyResetTimer=null;
const energyBurstsSeen=new Set();
for(let i=0;i<28;i++){const particle=document.createElement('span');particle.className='spark';const angle=i*Math.PI*2/28,radius=48+(i%5)*12;particle.style.setProperty('--spark-x',Math.cos(angle)*radius+'px');particle.style.setProperty('--spark-y',Math.sin(angle)*radius*.7+'px');particle.style.setProperty('--spark-rotate',i*31+'deg');particle.style.setProperty('--spark-color',i%2?'#8deaff':'#d3dae0');particle.style.setProperty('--spark-delay',(i%4)*.018+'s');energyEffect.append(particle)}
function updateEnergy(best,target,position,ready,cycle){
 if(energyCurrent?.cycle!==cycle){clearTimeout(energyBurstTimer);clearTimeout(energyResetTimer);energyBurstTimer=null;energyArena.classList.remove('exploding','reached')}
 const valid=ready&&best!=null&&target>0,reached=valid&&best>=target,key=valid?String(cycle)+':'+String(best):null;
 const previousKey=energyCurrent?.key;energyCurrent={key,reached,cycle};
 energyArena.style.setProperty('--fill',String((position||0)/2)+'%');energyArena.style.setProperty('--core-inset',String(34*(position||0)/100)+'px');energyArena.classList.toggle('reached',reached);energyArena.classList.toggle('unavailable',!valid);
 energyArena.setAttribute('aria-valuenow',String(position||0));energyArena.setAttribute('aria-valuetext',!valid?'Target comparison unavailable':reached?'Best share meets or exceeds target difficulty':number(position)+'% on the logarithmic scale; target not reached');text('sniper-core-label',reached?'TARGET REACHED':'TARGET');
 if(!reached){clearTimeout(energyBurstTimer);energyBurstTimer=null;clearTimeout(energyResetTimer);energyArena.classList.remove('exploding');return}
 let seen=energyBurstsSeen.has(key);try{seen=seen||sessionStorage.getItem('bcm-btc-impact-'+key)==='1'}catch{}
 if(!seen&&(energyBurstTimer==null||previousKey!==key)){clearTimeout(energyBurstTimer);energyBurstTimer=setTimeout(()=>{energyBurstTimer=null;if(!energyCurrent?.reached||energyCurrent.key!==key)return;energyBurstsSeen.add(key);try{sessionStorage.setItem('bcm-btc-impact-'+key,'1')}catch{}energyArena.classList.remove('exploding');void energyArena.offsetWidth;energyArena.classList.add('exploding');clearTimeout(energyResetTimer);energyResetTimer=setTimeout(()=>energyArena.classList.remove('exploding'),1650)},950)}
}
function render(d){
 if(!d.fresh){d={...d,ledger_available:false,windows:{},workers:[],shares:[],display_shares:[],candidates:[],peak_windows:{},ledger_confirmed_blocks:null,network_difficulty:null,pool_hashrate:null,estimates:{},node:{}}}
 if(!d.ledger_available){d={...d,windows:{},workers:[],shares:[],display_shares:[],candidates:[],peak_windows:{},ledger_confirmed_blocks:null}}
 lastSnapshot=d;
 const {stratumPort, stratumHighPort}=document.documentElement.dataset;
 const host=d.lan_host||(stratumPort?location.hostname:'umbrel.local');
 const endpointHost=host.includes(':')&&!host.startsWith('[')?'['+host+']':host;
 text('asic-endpoint','stratum+tcp://'+endpointHost+':'+(stratumPort||'3338'));
 text('rental-endpoint','stratum+tcp://'+endpointHost+':'+(stratumHighPort||'4338'));
 const n=d.node||{},w=d.windows||{},five=w['300']||{},fifteen=w['900']||{};
 text('blocks',number(n.blocks));text('headers',number(n.headers));text('peers',number(n.connections));text('free',storage(n.disk_free));text('progress-text',n.verification==null?'—':number(n.verification)+'%');$('progress').value=n.verification||0;
 const ready=d.fresh&&d.mining_ready;
 text('sync-tag',!d.fresh?'Snapshot unavailable':n.ibd?'Synchronizing':n.fork_verified?'BTC chain verified':'Verifying chain');text('ready',ready?'Ready · Local network only':'Not ready · Do not connect miners yet');
 rateCard('network-hash-card',d.fresh?d.estimates?.network_hashrate:null);text('network-diff-card',d.fresh?compactDiff(d.network_difficulty):'—');
 rateCard('hash15',d.pool_hashrate);text('accepted',number(fifteen.accepted));text('rejected',number(fifteen.rejected));
 text('active-count',d.ledger_available?number((d.workers||[]).length):'—');text('active-caption','Share activity \u00b7 15 min');text('best-share',compactDiff(d.record_share?.proof_difficulty));text('record-share-note',d.record_share?'Found '+when(d.record_share.ts):'No recorded proof');$('best-share').title=d.record_share?'Highest accepted proof in retained history · '+when(d.record_share.ts):'No recorded proof';text('blocks-found',number(d.ledger_confirmed_blocks));const effort=d.fresh&&d.ledger_available&&d.pool_effort?.available&&d.network_difficulty>0?100*d.pool_effort.assigned_work/d.network_difficulty:null;text('pool-effort',effort==null?'—':number(effort)+'%');text('pool-effort-note',d.pool_effort?.basis==='pool_start'?'Since pool started':'Since last pool block');
 document.querySelectorAll('.rejected-card').forEach(card=>card.classList.toggle('has-rejections',fifteen.rejected>0));
 const smasher=d.block_smasher,best=d.fresh&&d.ledger_available&&smasher?.available?smasher.best_proof:null,target=d.network_difficulty;const logPercent=best!=null&&target>0?Math.min(100,100*Math.log10(1+best)/Math.log10(1+target)):null;
 text('sniper-best',compactDiff(best));text('sniper-target',compactDiff(target));updateEnergy(best,target,logPercent,ready,smasher?.cycle);text('smasher-period',smasher?.basis==='pool_start'?'Accepted proofs · Since pool started':'Accepted proofs · Since last confirmed pool block');
 const workers=$('workers'),workerCards=[];text('workers-heading','Workers ('+(d.ledger_available?number((d.workers||[]).length):'—')+')');
 for(const worker of d.workers||[]){
  const article=document.createElement('article');article.className='worker compact-worker';article.dataset.workerName=worker.name;
  const title=document.createElement('h3');title.className='worker-name';title.textContent=workerName(worker.name);
  const top=document.createElement('div');top.className='worker-topline';
  const hash=document.createElement('div'),strong=document.createElement('strong');strong.className='worker-rate';strong.textContent=rate(worker.hashrate5);strong.title='Accepted hashrate · Last 5 minutes';
  const speed=document.createElement('small');speed.className='worker-share-speed';speed.textContent=worker.shares_per_second==null?'— sh/s':Number(worker.shares_per_second).toLocaleString('en-US',{maximumFractionDigits:3})+' sh/s';speed.title='Accepted shares per second · Last 5 minutes';hash.append(strong,speed);
  const blocks=document.createElement('div');blocks.className='worker-blocks';const blockLabel=document.createElement('span');blockLabel.textContent='Blocks';
  const countLine=document.createElement('div');countLine.className='worker-block-count';const count=document.createElement('b');count.textContent=number(worker.blocks_verified);count.title=worker.block_count_available?'Blocks verified in the active BTC chain':'Block verification unavailable';countLine.append(count);
  if(worker.block_count_available&&worker.blocks_verified>0){const coin=document.createElement('img');coin.src='/btc-coin.png';coin.alt='Verified BTC block';coin.width=16;coin.height=16;coin.className='worker-block-coin';countLine.append(coin)}
  blocks.append(blockLabel,countLine);top.append(hash,blocks);
  const best=document.createElement('div');best.className='worker-best';best.textContent='Best: '+compactDiff(worker.best_proof);best.title='Highest accepted proof recorded for this worker - no time limit';
  const last=document.createElement('div');last.className='worker-last';let age='—';if(worker.last_share!=null){const seconds=Math.max(0,Math.floor((d.server_time||d.ledger_at||d.generated_at)-worker.last_share));age=seconds<60?seconds+'s ago':seconds<3600?Math.floor(seconds/60)+'m ago':Math.floor(seconds/3600)+'h ago'}last.textContent='Last: '+compactDiff(worker.last_proof)+' · '+age;last.title=worker.last_share?when(worker.last_share):'No accepted share in the last 15 minutes';
  const latency=document.createElement('div');latency.className='worker-latency';const latencyLabel=document.createElement('span');latencyLabel.textContent='Pool latency';const latencyValue=document.createElement('b');const reading=workerLatency(d,worker);latencyValue.textContent=reading.text;latencyValue.title=reading.title;latency.append(latencyLabel,latencyValue);
  const fraction=five.hashrate>0?100*worker.hashrate5/five.hashrate:0;const share=document.createElement('div');share.className='worker-share';const progress=document.createElement('progress');progress.max=100;progress.value=fraction;progress.setAttribute('aria-label','Share of accepted hashrate');const caption=document.createElement('small');caption.textContent=number(fraction)+'% of total';caption.title='Share of selected accepted hashrate · Last 5 minutes';share.append(progress,caption);
  article.append(title,top,best,last,latency,share);workerCards.push(article)
 }
 if(!(d.workers||[]).length){const p=document.createElement('p');p.className='empty';p.textContent=d.ledger_available?'No recorded worker activity for this address in the last 15 minutes.':'Worker telemetry is unavailable.';workerCards.push(p)}
 reconcileWorkers(workers,workerCards);
 const displayShares=(d.display_shares||d.shares||[]).filter(s=>Number.isFinite(s.proof_difficulty)&&s.proof_difficulty>=1000000).slice(0,80);
 if(displayShares.length){$('share-rows').replaceChildren();for(const s of displayShares)row($('share-rows'),[when(s.ts),workerName(s.name),compactDiff(s.proof_difficulty),s.status==='Rejected'?'Rejected · '+s.reason:'Accepted'],['','','',s.status==='Rejected'?'bad':'good'])}else emptyTable('share-rows','No shares meet the selected minimum difficulty.',4);

 if((d.candidates||[]).length){$('candidate-rows').replaceChildren();for(const c of d.candidates){const status=c.verified_active?'Verified in active chain':c.status==='rejected'?'Rejected · '+(c.submit_error||'backend rejected'):c.verified_orphan?'Orphaned / reorged':'Candidate · awaiting chain verification';row($('candidate-rows'),[number(c.height),c.hash,status,c.verified_active?number(c.confirmations):'—'],['','hash',c.verified_active?'good':c.status==='rejected'?'bad':'',''])}}else emptyTable('candidate-rows',d.ledger_available?'No real BTC candidates recorded.':'Candidate history will appear once mining starts.',4);

 text('selection',selectedAddress?'Miner · '+selectedAddress:'Pool overview · BTC SOLO');
 text('network-rate',rate(d.estimates?.network_hashrate));text('network-diff',compactDiff(d.network_difficulty));text('network-reward',d.estimates?.reward==null?'—':number(d.estimates.reward)+' BTC');text('network-height',number(n.blocks));
 text('username',(selectedAddress||'YOUR_BTC_ADDRESS')+'.worker');
 text('history-events',number(displayShares.length));updateEstimates();
 window.dispatchEvent(new CustomEvent('btc-telemetry',{detail:d}));
 text('updated',d.fresh?'Snapshot age: '+number(d.snapshot_age)+' s · Updated '+new Date().toLocaleTimeString('en-US'):'Telemetry unavailable · Waiting for a fresh snapshot');
}
function updateEstimates(){const d=lastSnapshot;if(!d)return;const input=$('estimate-rate').value.trim(),measured=d.windows?.['900']?.hashrate;const hash=input===''?measured:Number(input)*Number($('estimate-unit').value),difficulty=d.network_difficulty,valid=d.fresh&&d.mining_ready&&Number.isFinite(hash)&&hash>0&&difficulty>0,blocks=valid?hash*86400/(difficulty*2**32):null;const hours=blocks>0?24/blocks:null;const expected=hours==null?'—':hours<24?number(hours)+' hours':number(hours/24)+' days';const reward=d.estimates?.reward;const root=$('estimate-rows');root.replaceChildren();for(const [label,value] of [['Your hashrate',Number.isFinite(hash)&&hash>=0?rate(hash):'—'],['Network hashrate',rate(d.estimates?.network_hashrate)],['Network difficulty',compactDiff(difficulty)],['Network share',valid&&d.estimates?.network_hashrate>0?estimateNumber(100*hash/d.estimates.network_hashrate)+'%':'—'],['Expected blocks / day',blocks==null?'—':estimateNumber(blocks)],['Expected blocks / week',blocks==null?'—':estimateNumber(blocks*7)],['Mean time to find',expected],['Reward / block',reward==null?'—':number(reward)+' BTC'],['Expected BTC / day',blocks==null||reward==null?'—':estimateNumber(blocks*reward)+' BTC']]){const row=document.createElement('div'),name=document.createElement('span'),valueNode=document.createElement('b');name.textContent=label;valueNode.textContent=value;row.append(name,valueNode);root.append(row)}}
$('estimate-rate').oninput=updateEstimates;$('estimate-unit').onchange=updateEstimates;
let requestGeneration=0,inFlight=false;
async function refresh(){if(inFlight)return;inFlight=true;const generation=++requestGeneration;try{let response=await fetch('/status.json'+(selectedAddress?'?address='+encodeURIComponent(selectedAddress):''),{cache:'no-store'});if(!response.ok)throw Error('feed');let data=await response.json();if(!scopeInitialized){scopeInitialized=true;selectedAddress=data.payout||'';$('miner-address').value=selectedAddress;if(selectedAddress){response=await fetch('/status.json?address='+encodeURIComponent(selectedAddress),{cache:'no-store'});if(!response.ok)throw Error('feed');data=await response.json()}}if(generation!==requestGeneration)return;render(data)}catch{if(generation===requestGeneration){if(lastSnapshot)render({...lastSnapshot,fresh:false});text('ready','Readiness unavailable')}}finally{if(generation===requestGeneration)inFlight=false}}
function selectScope(address){selectedAddress=address;scopeInitialized=true;requestGeneration++;inFlight=false;$('miner-address').value=address;const url=new URL(location.href);url.search='';url.searchParams.set(address?'address':'view',address||'pool');history.replaceState(null,'',url);text('lookup-error','');refresh()}
$('miner-address').value=selectedAddress;$('lookup-form').onsubmit=e=>{e.preventDefault();const address=$('miner-address').value.trim();if(!/^[a-zA-Z0-9]{14,100}$/.test(address)){text('lookup-error','Enter an BTC receiving address.');return}selectScope(address)};$('view-pool').onclick=()=>selectScope('');
async function copyText(value){if(navigator.clipboard&&isSecureContext){await navigator.clipboard.writeText(value);return}const box=document.createElement('textarea');box.value=value;box.setAttribute('readonly','');box.className='sr-only';document.body.append(box);box.select();const ok=document.execCommand('copy');box.remove();if(!ok)throw Error('Copy unavailable')}
document.querySelectorAll('[data-copy]').forEach(button=>button.onclick=async()=>{try{await copyText($(button.dataset.copy).textContent);text('copy-status','Copied to clipboard.')}catch{text('copy-status','Select and copy the connection value manually.')}});
refresh();setInterval(refresh,5000);

// Password hints change the displayed connection instructions only.
const rentalDiff=$('rental-diff');
if(rentalDiff){
 rentalDiff.oninput=()=>{const n=Number(rentalDiff.value),valid=Number.isSafeInteger(n)&&n>=1&&n<=50000000;text('custom-password',valid?'d='+n:'—');document.querySelector('[data-rental-copy="custom-password"]').disabled=!valid};
 document.querySelectorAll('[data-rental-copy]').forEach(button=>button.onclick=async()=>{try{await copyText($(button.dataset.rentalCopy).textContent);text('copy-status','Copied to clipboard.')}catch{text('copy-status','Select and copy the password manually.')}});
}

