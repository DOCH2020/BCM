(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.BabelGame=api;})(typeof globalThis==='undefined'?this:globalThis,function(){'use strict';
const thresholds=Object.freeze([.1,.25,.5,1,2,5,10,25,50,75,90,100]);
function state(data){
 const fresh=data?.fresh===true&&data?.ledger_available===true&&data?.node?.fork_verified===true;
 const best=data?.record_share?.proof_difficulty,difficulty=data?.network_difficulty;
 const valid=fresh&&Number.isFinite(best)&&best>=0&&Number.isFinite(difficulty)&&difficulty>0;
 const percent=valid?best/difficulty*100:null;
 const earned=Array.isArray(data?.babel?.unlocked)?data.babel.unlocked:[];
 const unlocked=thresholds.map((t,i)=>earned[i]===true);
 const blocks=fresh?(data.candidates||[]).filter(b=>b.verified_active===true&&b.confirmations>0):[];
 return Object.freeze({fresh,live:fresh&&data?.mining_ready===true,percent,
  unlocked,maxLevel:unlocked.lastIndexOf(true)+1,summit:blocks.length>0,
  blocks:blocks.map(b=>b.hash),scope:data?.babel?.scope||''});
}
function canVisit(level,s){return Number.isInteger(level)&&level>=0&&level<=s.maxLevel;}
function activity(data){
 const now=data?.server_time??data?.generated_at;
 const workers=(Array.isArray(data?.workers)?data.workers:[]).filter(w=>Number.isFinite(now)&&Number.isFinite(w.last_share)&&now-w.last_share>=0&&now-w.last_share<300&&Number.isFinite(w.hashrate5)&&w.hashrate5>0).length;
 const shares=(Array.isArray(data?.shares)?data.shares:[]).filter(s=>s.status==='Accepted'&&Number.isFinite(s.ts)&&s.ts>0&&Number.isFinite(now)&&s.ts<=now);
 const latest=shares.reduce((best,s)=>!best||s.ts>best.ts?s:best,null);
 const window=data?.windows?.['300'];
 const count=n=>Number.isSafeInteger(n)&&n>=0?n:null;
 return {workers,accepted:count(window?.accepted),rejected:count(window?.rejected),latest,
  recent:latest!==null&&now-latest.ts<30,
  key:latest?JSON.stringify([latest.ts,latest.name,latest.proof_difficulty]):null};
}
return Object.freeze({thresholds,state,canVisit,activity});
});
