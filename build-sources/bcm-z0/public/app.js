const $=id=>document.getElementById(id),text=(id,v)=>$(id).textContent=v,number=String;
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
window.addEventListener('z0-telemetry',syncEnergyVisibility);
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
 let seen=energyBurstsSeen.has(key);try{seen=seen||sessionStorage.getItem('bcm-z0-impact-'+key)==='1'}catch{}
 if(!seen&&(energyBurstTimer==null||previousKey!==key)){clearTimeout(energyBurstTimer);energyBurstTimer=setTimeout(()=>{energyBurstTimer=null;if(!energyCurrent?.reached||energyCurrent.key!==key)return;energyBurstsSeen.add(key);try{sessionStorage.setItem('bcm-z0-impact-'+key,'1')}catch{}energyArena.classList.remove('exploding');void energyArena.offsetWidth;energyArena.classList.add('exploding');clearTimeout(energyResetTimer);energyResetTimer=setTimeout(()=>energyArena.classList.remove('exploding'),1650)},950)}
}
let current={},at=0;
function theme(mode){
 document.documentElement.dataset.theme=mode;
 text('theme',mode==='light'?'Dark mode':'Light mode');
 $('theme').setAttribute('aria-label',$('theme').textContent);
}
theme(localStorage.getItem('z0-theme')||'dark');
$('theme').onclick=()=>{theme(document.documentElement.dataset.theme==='dark'?'light':'dark');localStorage.setItem('z0-theme',document.documentElement.dataset.theme)};
const lanes={
 sha:['SHA256d','S21 / Bitaxe','Stratum v1',3371,'TCP'],
 scrypt:['Scrypt','L9 / L7','Stratum v1',3372,'TCP'],
 qpow:['QPoW','GPU / CPU','z0-miner · QUIC',3373,'UDP']
};
let gpuTab='pool';
for(const kind of ['bench','pool']) $('gpu-'+kind).onclick=()=>{gpuTab=kind;renderGPU()};
const vdRuns={"up":{"change":60.813,"peak":45.9,"rejected":[244.12],"shares":[[16.125,256],[21.11,256],[26.516,256],[31.469,256],[36.344,256],[51.594,256],[52.0,256],[56.797,256],[66.953,512],[92.203,512],[97.172,512],[107.297,512],[112.391,512],[112.594,512],[117.922,512],[132.875,512],[168.219,512],[173.438,512],[234.063,512],[254.0,512],[279.485,512],[289.75,512],[294.5,512]]},"down":{"change":61.313,"peak":45.8,"rejected":[],"shares":[[57.313,512],[67.313,256],[92.781,256],[98.063,256],[113.094,256],[138.344,256],[143.359,256],[158.453,256],[163.594,256],[163.906,256],[163.938,256],[219.297,256],[234.25,256],[234.281,256],[234.5,256],[249.797,256],[249.875,256],[259.797,256],[259.859,256],[264.625,256],[269.734,256],[279.813,256],[280.188,256],[289.891,256]]}};
let activeLane='sha';
function selectLane(id){
 if(activeLane!==id)$('recordings').open=false;
 activeLane=id;
 for(const k of Object.keys(lanes)){
  $(k).classList.toggle('selected',k===id);
  $(k).setAttribute('aria-pressed',String(k===id));
 }
 const [name,hardware,protocol,port,transport]=lanes[id];
 text('family',name+' mining statistics');
 text('hardware',hardware);
 text('endpoint',port+' / '+transport+' · Closed');
 text('protocol',protocol+' · Port '+port+' / '+transport);
 text('port-note',id==='qpow'?'Quantus integration pending. Port closed.':'Solo payout testing pending. Port closed.');
 renderWorkers();
}
for(const id of Object.keys(lanes))$(id).onclick=()=>selectLane(id);
selectLane('sha');
$('preview').onclick=()=>{
 $('preview').disabled=true;const key=Date.now();
 text('smasher-period','Animation preview · No mining data');
 updateEnergy(1,2,65,true,key);
 setTimeout(()=>updateEnergy(2,2,100,true,key),750);
 setTimeout(()=>{updateEnergy(null,null,0,false,0);$('preview').disabled=false;renderWorkers();},3600);
};
$('round-help').onclick=()=>alert($('round-help').title);
function tick(){
 const n=current.online?Math.floor(current.tip_age+(performance.now()-at)/1000):null;
 text('round-elapsed',n===null?'—':[Math.floor(n/3600),Math.floor(n/60)%60,n%60].map(x=>String(x).padStart(2,'0')).join(':'));
 $('round-time-bar').value=Math.min(100,n*100/30);
}
const syncSamples=[];
function syncAge(seconds){
 const minutes=Math.floor(seconds/60),hours=Math.floor(minutes/60);
 if(hours>=24)return Math.floor(hours/24)+'d '+hours%24+'h';
 if(hours)return hours+'h '+minutes%60+'m';
 return minutes?minutes+'m '+seconds%60+'s':seconds+'s';
}
function renderSync(s,now){
 const box=$('z-trend');
 if(!box)return;
 const {height,tip_age:age}=s;
 const valid=s.online&&!s.conflict&&Number.isSafeInteger(height)&&height>=0&&
   Number.isSafeInteger(age)&&age>=0;
 box.hidden=!valid;
 const prev=syncSamples.at(-1);
 if(!valid||!(s.inbound+s.outbound>0)||prev&&(now-prev.now>35||height<prev.height||now<prev.now))
  syncSamples.length=0;
 if(!valid)return;
 text('z-age','Latest Z0 block · '+syncAge(age)+' ago');
 if(!(s.inbound+s.outbound>0)){
  text('z-rate','Waiting for peers');
  return;
 }
 syncSamples.push({now,height,age});
 while(now-syncSamples[0].now>300)syncSamples.shift();
 const first=syncSamples[0],elapsed=Math.floor(now-first.now);
 const gain=height-first.height,change=first.age-age;
 let rate='Measuring progress…';
 if(elapsed>=60){
  rate=gain.toLocaleString()+(gain===1?' block':' blocks')+' in '+syncAge(elapsed);
  if(age>180&&Math.abs(change)>=30)
   rate+=' · Block age '+(change>0?'down ':'up ')+syncAge(Math.abs(change));
 }
 text('z-rate',rate);
}
function renderProgress(d){
 const {height,headers}=d;
 const valid=d.online && Number.isSafeInteger(height) && Number.isSafeInteger(headers) &&
   headers>0 && height>=0 && height<=headers;
 $('d-progress').hidden=!valid;
 if(!valid){
  $('d-bar').removeAttribute('value');
  for(const id of ['d-percent','d-fraction','d-remaining'])text(id,'');
  return;
 }
 const percent=height===headers?100:Math.min(99.9,100*height/headers);
 text('d-percent',percent.toFixed(1)+'%');
 $('d-bar').max=headers;
 $('d-bar').value=height;
 text('d-fraction',height.toLocaleString()+' of '+headers.toLocaleString()+' known headers');
 const left=headers-height;
 text('d-remaining',left.toLocaleString()+(left===1?' block remaining':' blocks remaining'));
}
async function refresh(){
 try{
  if(location.protocol==='file:')throw Error();
  const response=await fetch('api/status',{signal:AbortSignal.timeout(5000)});
  if(!response.ok)throw Error();
  current=await response.json();at=performance.now();
 }catch{current={}}
 renderWorkers();
 const d=current.dgb||{};
 renderSync(current,performance.now()/1000);
 renderProgress(d);
 text('parent-state',!d.online?'Node unavailable':!d.peers?'Seeking peers':d.ibd||d.height!==d.headers?'Syncing':'Node responding');
 for(const field of ['height','headers','peers'])text('d-'+field,d.online&&Number.isSafeInteger(d[field])?d[field].toLocaleString():'—');
 text('anchor',current.anchor_height==null?'—':current.anchor_height.toLocaleString()+(current.anchor_fresh?' · Fresh':' · Stale'));
 text('relay',current.relay||'Waiting for sync');
 for(const algo of ['sha256d','scrypt'])
  text('check-'+algo,current.template_checks?.[algo]||'Waiting for sync');
 text('gate','Mining disabled · '+(current.reason||'Waiting for node reports'));
 text('state',current.online?(current.conflict?'Finality conflict':current.tip_age>180?'Behind chain tip':current.stalled?'Node stalled':'Node responding'):'Node unavailable');
 for(const id of ['height','finalized_height','inbound','outbound'])text(id,current.online?current[id].toLocaleString():'—');
 text('round-height',$('height').textContent);tick();
 text('stamp',location.protocol==='file:'?'Offline preview':'Checked '+new Date().toLocaleTimeString());
 if(location.protocol!=='file:')setTimeout(refresh,current.lab?2000:10000);
}
refresh();setInterval(tick,1000);


function formatWork(v){
 if(!Number.isFinite(v)||v<=0)return '—';
 return v<0.001?v.toExponential(2):v.toLocaleString('en-US',{maximumSignificantDigits:4,notation:'compact'});
}
function formatRate(v){
 if(!Number.isFinite(v))return '—';
 if(!v)return '0 H/s';
 const units=['H/s','kH/s','MH/s','GH/s','TH/s','PH/s','EH/s'];
 let i=0;
 while(v>=1000&&i<units.length-1){v/=1000;i++}
 return v.toLocaleString('en-US',{maximumSignificantDigits:3})+' '+units[i];
}
function renderGPU(){
 const card=$('gpu-lab');
 card.hidden=activeLane!=='qpow';
 if(card.hidden)return;
 const bench=gpuTab==='bench',run=bench?window.gpuHistory.bench:(current.gpu||window.gpuHistory.pool);
 for(const k of ['bench','pool']) $('gpu-'+k).setAttribute('aria-pressed',String(k===gpuTab));
 const live=run.live===true;
 text('gpu-state',live?'Live · Local test':run.incomplete?'Check session':run.stale?'Signal lost':run.finished?'Session ended':'Saved test');
 text('gpu-mode',bench?'CUDA · Five 60-second intervals · Offline benchmark':'CUDA · QUIC / UDP 3373 · Development shares only');
 text('gpu-rate-label',bench?'Raw hashrate':'Estimated hashrate');
 text('gpu-rate',run.rate.toFixed(2)+' MH/s');
 text('gpu-watts-label',live?'GPU power':'Mean GPU power');
 text('gpu-watts',run.watts.toFixed(1)+' W');
 text('gpu-temp-label',live?'Temperature':'Peak temperature');
 text('gpu-temp',run.temp.toFixed(1)+' °C');
 text('gpu-share-label',bench?'Valid solutions':'Accepted shares');
 text('gpu-share',run.shares.toLocaleString('en-US'));
 const v=run.temps,low=Math.min(...v),high=Math.max(...v);
 text('gpu-range',low.toFixed(1)+' – '+high.toFixed(1)+' °C');
 const path=v.map((t,i)=>(i?'L':'M')+(800*i/Math.max(1,v.length-1)).toFixed(1)+' '+(104-(t-30)*2).toFixed(1)).join(' ');
 $('gpu-line').setAttribute('d',path);
 $('gpu-area').setAttribute('d',path+' L800 108 L0 108 Z');
 text('gpu-time',Math.floor(run.seconds)+' s');
 text('gpu-detail',bench?'CPU verified · 5 ms between batches · No pool connected':run.jobs+' jobs · '+run.late+' stale · Difficulty 1,048,576 · No payouts');
}
function renderWorkers(){
 const recordings=$('recordings');
 const live=activeLane==='qpow'&&current.gpu?.live;
 recordings.hidden=activeLane==='scrypt';
 if(live&&recordings.dataset.live!=='true')recordings.open=true;
 recordings.dataset.live=String(!!live);
 text('recordings-title',activeLane==='sha'?'Saved tests · SHA256d':live?'GPU lab · Live':'Saved tests · GPU');
 renderGPU();
 $('asic-lab').hidden=activeLane!=='sha';
 const report=current.lanes?.[activeLane==='sha'?'sha256d':activeLane];
 const workers=$('workers');
 document.querySelector('.hero .muted').textContent=current.gpu?'Local GPU lab · No payouts':current.lab?'Simulation · Local workers only · No payouts':'SOLO development build · Mining disabled';
 document.querySelector('.round-header > div:last-child').textContent=current.lab?'Local simulation':'Z0 mainnet';
 text('port-note',activeLane==='qpow'?'Quantus integration pending. Port closed.':report?'Loopback test only. No rewards.':'Solo payout testing pending. Port closed.');
 workers.replaceChildren();
 const [name,,,port,protocol]=lanes[activeLane];
 text('endpoint',port+' / '+protocol+(report?' · Local test':' · Closed'));
 if(activeLane==='qpow' && current.gpu?.live){
  text('endpoint','3373 / UDP · Isolated lab');
  text('port-note','Loopback inside the GPU test container. No external access.');
 }
 text('workers-heading',name+' workers');
 text('accepted',report?.accepted??'—');
 text('rejected',report?.rejected??'—');
 text('active-count',report?.active??'—');
 text('hash15',formatRate(report?.hashrate));
 text('best-share',formatWork(report?.best));
 if(!$('preview').disabled){
  text('sniper-best',formatWork(report?.best));
  text('smasher-period',report?.best?'15 min · Target unavailable':'Waiting for shares');
 }
 if(!report?.workers?.length){
  const note=document.createElement('p');
  note.className='empty';
  note.textContent=activeLane==='qpow'&&current.gpu?.live?'One isolated CUDA worker · See GPU lab above.':report?'No worker activity in the last 15 minutes.':'No mining listener active for '+name+'.';
  workers.append(note);return;
 }
 for(const worker of report.workers){
  const row=document.createElement('article');row.className='worker-detail';
  const age=worker.last_age;
  const details=[['Worker ID',worker.worker],['Status',worker.connected?'Connected':'Disconnected'],
   ['Rate · 15 min',formatRate(worker.hashrate)],['Accepted',worker.accepted],['Rejected',worker.rejected],
   ['Best share',formatWork(worker.best)],['Last submit',age==null?'—':age<60?age+' s ago':Math.floor(age/60)+' min ago']];
  for(const [label,value] of details){
   const cell=document.createElement('div'),key=document.createElement('small'),val=document.createElement('b');
   key.textContent=label;val.textContent=value;cell.append(key,val);row.append(cell);
  }
  for(const [i,profile] of (worker.profiles||[]).entries()){
   const detail=document.createElement('div');
   detail.className='vd-live';
   const title=document.createElement('b');
   title.textContent=(profile.adaptive?'VarDiff':'Fixed')+' · '+formatWork(profile.difficulty);
   const meta=document.createElement('span');
   meta.textContent='Connection '+(i+1)+(profile.adaptive?' · Target '+profile.target_seconds+' s · Changes '+profile.changes:'');
   detail.append(title,meta);row.append(detail);
  }
  workers.append(row);
 }
}

function showTrial(id){
 const run=vdRuns[id],up=id==='up',x=run.change*3;
 for(const key of Object.keys(vdRuns))$('vd-'+key).setAttribute('aria-pressed',String(key===id));
 text('vd-rate',(run.shares.reduce((s,r)=>s+r[1],0)*2**32/300/1e9).toFixed(1)+' GH/s');
 text('vd-ok',run.shares.length);
 text('vd-bad',run.rejected.length);
 text('vd-temp',run.peak+' °C');
 text('vd-switch','Changed at '+run.change.toFixed(1)+' s');
 text('vd-note','SHA256d · 10% allocation · '+(up?30:8)+' s target · 1 connection · No payouts');
 $('vd-step').setAttribute('d','M0 '+(up?80:20)+'H'+x+'V'+(up?20:80)+'H900');
 $('vd-marks').setAttribute('d',run.shares.map(([t,d])=>'M'+(3*t)+' '+(d===512?11:71)+'v18').join(' '));
 $('vd-reject').setAttribute('d',run.rejected.map(t=>'M'+(3*t)+' '+(t>run.change&&up?8:68)+'v24').join(' '));
 $('vd-late').hidden=!run.rejected.length;
}
for(const key of Object.keys(vdRuns))$('vd-'+key).onclick=()=>showTrial(key);
showTrial('up');
