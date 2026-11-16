'use strict';
let roundSnapshot=null;
const ROUND_REFERENCE_SECONDS=600;
function roundDuration(seconds){const n=Math.max(0,Math.floor(seconds)),d=Math.floor(n/86400);return(d?d+'d ':'')+String(Math.floor(n%86400/3600)).padStart(2,'0')+':'+String(Math.floor(n%3600/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')}
function updateRoundClock(){
 const el=document.getElementById('round-elapsed');if(!el||!roundSnapshot)return;
 const d=roundSnapshot.data,r=d.round,delta=Math.max(0,(performance.now()-roundSnapshot.at)/1000);
 const valid=d.fresh&&d.ledger_available&&d.template_ready&&r?.available&&(d.snapshot_age||0)+delta<35;
 const elapsed=valid?Math.max(0,d.server_time+delta-r.started_at):null;
 el.textContent=elapsed==null?'—':roundDuration(elapsed);
 const bar=document.getElementById('round-time-bar');
 bar.value=elapsed==null?0:Math.min(100,100*elapsed/ROUND_REFERENCE_SECONDS);
 bar.title=elapsed==null?'Round time unavailable':'Elapsed '+roundDuration(elapsed)+' / approximately '+roundDuration(ROUND_REFERENCE_SECONDS)+' network target interval. This is not a deadline or block probability.';
}
function renderRound(d){
 if(!document.getElementById('round-panel'))return;
 roundSnapshot={data:d,at:performance.now()};
 const r=d.round,valid=d.fresh&&d.ledger_available&&d.template_ready&&r?.available&&d.network_difficulty>0;
 const t=(id,value)=>document.getElementById(id).textContent=value;
 t('round-height',valid?number(r.height):'—');t('round-target',valid?compactDiff(d.network_difficulty):'—');

 document.getElementById('round-help').title='Time since the pool observed this network tip. Resets on a new tip or reorg. The bar follows elapsed time against the 10-minute network target interval, not mining progress or a deadline. It stays full after 10 minutes until the next tip.'+(d.mode==='PPLNS'?' The PPLNS payout window continues across rounds.':'');
 updateRoundClock();
}
window.addEventListener('btc-telemetry',event=>renderRound(event.detail));
setInterval(updateRoundClock,1000);
